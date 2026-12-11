"""Embedding backends: a semantic one for real use and a deterministic one for tests."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

DEFAULT_DIM = 384
DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
_TOKEN = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    """Minimal interface both backends implement."""

    dim: int

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


def normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return [0.0 for _ in vector]
    return [value / norm for value in vector]


class HashingEmbedder:
    """Deterministic bag-of-tokens embedder. Fast, offline, and *not* semantic.

    It exists so the test suite and the offline harness never download a model or
    touch the network. Retrieval quality with this backend is lexical by design.
    """

    def __init__(self, dim: int = DEFAULT_DIM) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim

    def _vector(self, text: str) -> list[float]:
        counts: dict[str, int] = {}
        for token in _TOKEN.findall(text.lower()):
            counts[token] = counts.get(token, 0) + 1
        vector = [0.0] * self.dim
        for token, count in counts.items():
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            slot = int.from_bytes(digest, "big") % self.dim
            vector[slot] += 1.0 + math.log(count)
        return normalize(vector)

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class FastEmbedEmbedder:
    """Local ONNX embeddings via fastembed (no torch, no API key)."""

    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: Path | None = None) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(
            model_name=model_name,
            cache_dir=str(cache_dir) if cache_dir else None,
        )
        self.dim = int(self._model.embedding_size)

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = [
            [float(value) for value in vector] for vector in self._model.passage_embed(texts)
        ]
        return [normalize(vector) for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        vectors = [[float(value) for value in vector] for vector in self._model.query_embed(text)]
        return normalize(vectors[0])


def build(backend: str, model_name: str, cache_dir: Path | None = None) -> Embedder:
    """Create the configured embedder. ``hashing`` exists for offline runs and tests."""
    normalized = backend.strip().lower()
    if normalized == "hashing":
        return HashingEmbedder()
    if normalized == "fastembed":
        return FastEmbedEmbedder(model_name=model_name, cache_dir=cache_dir)
    raise ValueError(f"unknown embedder backend {backend!r}; expected 'fastembed' or 'hashing'")
