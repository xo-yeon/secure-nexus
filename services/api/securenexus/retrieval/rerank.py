from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from securenexus.retrieval.search import Hit


class Reranker(Protocol):
    def rerank(self, query: str, hits: list[Hit], k: int) -> list[Hit]: ...


class NoopReranker:
    def rerank(self, query: str, hits: list[Hit], k: int) -> list[Hit]:
        return hits[:k]


class BgeReranker:
    """Local cross-encoder reranker (BAAI/bge-reranker-v2-m3, live/Phase 2)."""

    model_name: str = "BAAI/bge-reranker-v2-m3"

    def __init__(self) -> None:
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name)
        return self._model

    def rerank(self, query: str, hits: list[Hit], k: int) -> list[Hit]:
        if not hits or k <= 0:
            return []
        model = self._load()
        pairs = [(query, h.text) for h in hits]
        scores = model.predict(pairs)
        ranked = sorted(
            zip(hits, scores, strict=True),
            key=lambda item: (-float(item[1]), -item[0].score, item[0].chunk_id),
        )
        return [h for h, _ in ranked[:k]]
