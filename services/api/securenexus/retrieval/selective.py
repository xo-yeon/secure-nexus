"""Opt-in local scoring. The caller owns one worker for the application lifetime."""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from math import isfinite
from threading import Lock
from time import perf_counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from securenexus.retrieval.search import Hit

Scorer = Callable[[str, list[str]], Sequence[float]]
DecisionObserver = Callable[[str, int, float], None]


class BgeScorer:
    """Load only pinned local weights, before accepting requests."""

    name = "BAAI/bge-reranker-v2-m3"
    revision = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"

    def __init__(self) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.tokenizer = AutoTokenizer.from_pretrained(
            self.name, revision=self.revision, local_files_only=True, truncation_side="right"
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            self.name, revision=self.revision, local_files_only=True, use_safetensors=True
        ).eval()
        if self.device == "mps":
            self.model.half()
        self.model.to(self.device)

    def __call__(self, query: str, passages: list[str], *, max_tokens: int = 512) -> list[float]:
        import torch

        if not 1 <= max_tokens <= 512:
            raise ValueError("Invalid pair length")
        # Keep the question intact. Each passage starts with the title.
        batch = self.tokenizer([query] * len(passages), passages, truncation="only_second",
                               max_length=max_tokens, padding="max_length" if max_tokens < 512 else True,
                               return_tensors="pt")
        if batch["input_ids"].shape[1] > max_tokens:
            raise ValueError("Oversized reranking input")
        with torch.inference_mode():
            return self.model(**batch.to(self.device)).logits.flatten().float().tolist()


class SelectiveReranker(AbstractContextManager):
    def __init__(
        self,
        scorer: Scorer | None,
        p95_ms: Mapping[int, float],
        *,
        limit: int = 4,
        always: bool = False,
        observe: DecisionObserver | None = None,
    ) -> None:
        if limit not in (2, 3, 4) or (always and limit != 4):
            raise ValueError("Use selective 2/3/4 or always 4")
        if any(not isfinite(t) or t < 0 for t in p95_ms.values()):
            raise ValueError("Invalid batch latency")
        self.limit = limit
        self.always = always
        self._scorer = scorer
        self._p95 = dict(p95_ms)
        self._observe = observe
        self._slot = Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rerank")

    def __exit__(self, *args) -> None:
        self._pool.shutdown(wait=True)

    def _score(self, query: str, passages: list[str], received: float) -> tuple[str, list[float]]:
        size = len(passages)
        if self._scorer is None or size not in self._p95:
            return "unready", []
        now = perf_counter()
        budget_ms = min(100.0, 450.0 - (now - received) * 1000)
        deadline = now + budget_ms / 1000
        if budget_ms <= 0 or budget_ms < self._p95[size]:
            return "budget", []
        if not self._slot.acquire(blocking=False):
            return "busy", []
        try:
            future = self._pool.submit(self._scorer, query, passages)
        except RuntimeError:
            self._slot.release()
            return "unready", []
        # A timed-out job still owns the only slot until inference actually stops.
        future.add_done_callback(lambda _: self._slot.release())
        try:
            values = future.result(timeout=max(0, deadline - perf_counter()))
            scores = [float(x) for x in values]
            if len(scores) != size or not all(map(isfinite, scores)):
                return "error", []
        except TimeoutError:
            return "timeout", []
        except Exception:
            return "error", []
        if perf_counter() > deadline:
            return "timeout", []
        return "applied", scores

    def reorder(
        self, query: str, hits: list[Hit], *, received: float, agreed: bool,
        priority: Callable[[Hit], tuple[int, int]],
    ) -> list[Hit]:
        start = perf_counter()
        positions: dict[str, int] = {}
        for index, hit in enumerate(hits):
            positions.setdefault(hit.document_id, index)
        top = priority(hits[0]) if hits else None
        slots = [i for i in positions.values() if priority(hits[i]) == top][:self.limit]
        if len(positions) < 2:
            reason = "too_few"
        elif len(slots) < 2:
            reason = "unique_title" if top == (0, 0) else "priority"
        elif agreed and not self.always:
            reason = "agreement"
        else:
            passages = [f"{hits[i].title}\n{hits[i].text}" for i in slots]
            reason, scores = self._score(query, passages, received)
            if scores:
                # The model supplies scores only, never new content or candidates.
                ranked = sorted(zip(scores, slots, strict=True), key=lambda pair: -pair[0])
                reordered = hits.copy()
                for target, (_, source) in zip(slots, ranked, strict=True):
                    reordered[target] = hits[source]
                hits = reordered
        if self._observe is not None:
            self._observe(reason, len(slots), (perf_counter() - start) * 1000)
        return hits
