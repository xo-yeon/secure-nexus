from __future__ import annotations

import hashlib
import math
from typing import Any, Protocol


class Embedder(Protocol):
    name: str
    dim: int
    is_private: bool

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashEmbedder:
    """Deterministic char 3-gram hashing embedder for offline tests and fake demos."""

    def __init__(self, dim: int = 256) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim
        self.name = f"hash-{dim}"
        self.is_private = True

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        normalized = " ".join(text.lower().split())
        if not normalized:
            vec[0] = 1.0
            return vec

        grams = (
            [normalized[i : i + 3] for i in range(len(normalized) - 2)]
            if len(normalized) >= 3
            else [normalized]
        )
        for gram in grams:
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            raw = int.from_bytes(digest, "big")
            idx = raw % self.dim
            sign = 1.0 if (raw >> 63) == 0 else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


class BgeM3Embedder:
    """Local private BGE-M3 (1024-dim) embedder via sentence-transformers (live mode)."""

    name: str = "BAAI/bge-m3"
    dim: int = 1024
    is_private: bool = True

    def __init__(self) -> None:
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.name)
        return self._model

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        encoded = model.encode(texts, normalize_embeddings=True)
        return [list(map(float, row)) for row in encoded]
