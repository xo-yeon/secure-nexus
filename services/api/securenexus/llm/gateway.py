from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import os
import time
from typing import Protocol

import httpx

from securenexus.config import Settings
from securenexus.policy.classification import Classification, max_classification
from securenexus.policy.routing import ModelRoute, route_for
from securenexus.retrieval.search import Hit


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class LLMClient(Protocol):
    name: str
    is_private: bool

    def complete(self, system: str, user: str) -> LLMResult: ...


class RoutingDenied(Exception):
    """Raised when policy, client availability, or private client failure blocks completion."""

    def __init__(self, reason_code: str = "routing_denied") -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


class FakeLLM:
    """Deterministic fake LLM for offline tests, demos, and security echo evaluation."""

    def __init__(
        self,
        name: str = "fake-private",
        is_private: bool = True,
        scripted: list[str] | None = None,
        echo_context: bool = False,
    ) -> None:
        self.name = name
        self.is_private = is_private
        self._scripted = list(scripted) if scripted is not None else []
        self._cursor = 0
        self.echo_context = echo_context
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> LLMResult:
        self.calls.append((system, user))
        if self.echo_context:
            text = user
        elif self._scripted:
            idx = min(self._cursor, len(self._scripted) - 1)
            text = self._scripted[idx]
            self._cursor += 1
        else:
            text = "INSUFFICIENT"

        input_tokens = max(1, len(system.split()) + len(user.split()))
        output_tokens = max(1, len(text.split()))
        return LLMResult(
            text=text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=self.name,
        )


class OpenAICompatibleClient:
    """OpenAI-compatible /chat/completions client for Ollama, vLLM, or external endpoints (live)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        is_private: bool,
        api_key_env: str | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.name = model or "openai-compatible"
        self.is_private = is_private
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s

    def complete(self, system: str, user: str) -> LLMResult:
        headers = {"Content-Type": "application/json"}
        if self.api_key_env:
            key = os.getenv(self.api_key_env, "")
            if key:
                headers["Authorization"] = f"Bearer {key}"

        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0,
            },
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        return LLMResult(
            text=content,
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            model=str(data.get("model", self.model)),
        )


class AnthropicClient:
    """Official Anthropic Messages API client for approved external internal-only calls (live)."""

    is_private: bool = False

    def __init__(
        self,
        model: str = "claude-sonnet-5-5",
        api_key_env: str = "ANTHROPIC_API_KEY",
        max_tokens: int = 1024,
        timeout_s: float = 60.0,
    ) -> None:
        self.model = model
        self.name = model
        self.api_key_env = api_key_env
        self.max_tokens = max_tokens
        self.timeout_s = timeout_s

    def complete(self, system: str, user: str) -> LLMResult:
        import anthropic

        api_key = os.getenv(self.api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key environment variable: {self.api_key_env}")

        client = anthropic.Anthropic(api_key=api_key, timeout=self.timeout_s)
        msg = client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            temperature=0,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        parts = [block.text for block in msg.content if getattr(block, "type", None) == "text"]
        return LLMResult(
            text="\n".join(parts),
            input_tokens=int(getattr(msg.usage, "input_tokens", 0)),
            output_tokens=int(getattr(msg.usage, "output_tokens", 0)),
            model=str(getattr(msg, "model", self.model)),
        )


def make_external_client(settings: Settings) -> LLMClient | None:
    if not settings.external_llm_enabled:
        return None
    if settings.external_llm_provider == "anthropic":
        return AnthropicClient(
            model=settings.external_llm_model,
            api_key_env=settings.anthropic_api_key_env,
        )
    return OpenAICompatibleClient(
        base_url=settings.external_llm_base_url,
        model=settings.external_llm_model,
        is_private=False,
    )


class Gateway:
    """Single enforcement point for classification + question-approval LLM routing."""

    def __init__(
        self,
        private: LLMClient | None,
        external: LLMClient | None,
        settings: Settings,
        usage_sink: Callable[..., None],
        audit_sink: Callable[..., None] | None = None,
    ) -> None:
        self.private = private
        self.external = external
        self.settings = settings
        self.usage_sink = usage_sink
        self.audit_sink = audit_sink

    def _emit_denied(
        self,
        *,
        tenant_id: str,
        run_id: str,
        classification: Classification,
        reason_code: str,
        document_ids: list[str],
    ) -> None:
        if self.audit_sink is not None:
            self.audit_sink(
                tenant_id=tenant_id,
                action="routing_denied",
                decision="deny",
                reason_code=reason_code,
                document_ids=document_ids,
                meta={
                    "classification": classification.value,
                    "reason_code": reason_code,
                    "run_id": run_id,
                },
            )

    def complete(
        self,
        context: list[Hit],
        system: str,
        user: str,
        *,
        tenant_id: str,
        run_id: str,
    ) -> LLMResult:
        highest = max_classification(h.classification for h in context)
        doc_ids = sorted({h.document_id for h in context})
        route = route_for(highest, self.settings)

        # User questions stay private by default unless synthetic external transmission is explicitly enabled.
        if route is ModelRoute.EXTERNAL and not self.settings.allow_external_synthetic_questions:
            route = ModelRoute.PRIVATE if self.settings.private_llm_available else ModelRoute.DENY

        if route is ModelRoute.DENY:
            reason = (
                "restricted_classification"
                if highest is Classification.RESTRICTED
                else "private_unavailable"
            )
            self._emit_denied(
                tenant_id=tenant_id,
                run_id=run_id,
                classification=highest,
                reason_code=reason,
                document_ids=doc_ids,
            )
            raise RoutingDenied(reason)

        if route is ModelRoute.PRIVATE:
            if self.private is None or not self.private.is_private:
                self._emit_denied(
                    tenant_id=tenant_id,
                    run_id=run_id,
                    classification=highest,
                    reason_code="private_unavailable",
                    document_ids=doc_ids,
                )
                raise RoutingDenied("private_unavailable")
            client = self.private
        else:
            if self.external is None:
                self._emit_denied(
                    tenant_id=tenant_id,
                    run_id=run_id,
                    classification=highest,
                    reason_code="external_unavailable",
                    document_ids=doc_ids,
                )
                raise RoutingDenied("external_unavailable")
            client = self.external

        started = time.perf_counter()
        try:
            result = client.complete(system, user)
        except (httpx.TimeoutException, TimeoutError) as exc:
            reason = "private_timeout" if route is ModelRoute.PRIVATE else "external_timeout"
            self._emit_denied(
                tenant_id=tenant_id,
                run_id=run_id,
                classification=highest,
                reason_code=reason,
                document_ids=doc_ids,
            )
            raise RoutingDenied(reason) from exc
        except (httpx.ConnectError, ConnectionError, OSError) as exc:
            reason = (
                "private_connection_error"
                if route is ModelRoute.PRIVATE
                else "external_connection_error"
            )
            self._emit_denied(
                tenant_id=tenant_id,
                run_id=run_id,
                classification=highest,
                reason_code=reason,
                document_ids=doc_ids,
            )
            raise RoutingDenied(reason) from exc
        except Exception as exc:
            reason = "private_client_error" if route is ModelRoute.PRIVATE else "external_client_error"
            self._emit_denied(
                tenant_id=tenant_id,
                run_id=run_id,
                classification=highest,
                reason_code=reason,
                document_ids=doc_ids,
            )
            raise RoutingDenied(reason) from exc

        latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
        self.usage_sink(
            tenant_id=tenant_id,
            run_id=run_id,
            model=result.model,
            route=route.value,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            latency_ms=latency_ms,
        )
        return result
