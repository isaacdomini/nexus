from __future__ import annotations

import asyncio
import hashlib
import math
import os
import re
from typing import Any

from .config import get_settings

TOKEN_RE = re.compile(r"[a-z0-9]+")


def hash_embed(text: str, dim: int = 384) -> list[float]:
    """Deterministic lightweight 384-dim embedding for fast offline tests."""
    vec = [0.0] * dim
    tokens = TOKEN_RE.findall(text.lower())
    if not tokens:
        return vec
    features: list[str] = list(tokens)
    for tok in tokens:
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                features.append(f"3g:{tok[i:i+3]}")
    for feat in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


class EmbeddingService:
    def __init__(self, mode: str | None = None, model_name: str | None = None, cache_dir: str | None = None):
        settings = get_settings()
        self.mode = (mode or settings.embedding_mode).lower()
        self.model_name = model_name or settings.embedding_model
        self.dim = settings.embedding_dim
        self.cache_dir = cache_dir or settings.fastembed_cache_path
        self._model: Any = None
        self._ready: bool = self.mode == "hash"

    @property
    def is_ready(self) -> bool:
        return self._ready

    def _load_model_sync(self) -> None:
        if self.mode == "hash" or self._model is not None:
            self._ready = True
            return
        os.makedirs(self.cache_dir, exist_ok=True)
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=self.model_name, cache_dir=self.cache_dir)
        # Run a tiny warmup pass so ONNX runtime initializes before requests arrive
        next(iter(self._model.embed(["nexus warmup"])))
        self._ready = True

    async def warmup(self) -> None:
        await asyncio.to_thread(self._load_model_sync)

    def _embed_sync(self, text: str) -> list[float]:
        if self.mode == "hash":
            return hash_embed(text, self.dim)
        if self._model is None:
            self._load_model_sync()
        vec = next(iter(self._model.embed([text])))
        return [float(x) for x in vec.tolist()]

    async def embed(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed_sync, text)


_service: EmbeddingService | None = None


def get_embedding_service() -> EmbeddingService:
    global _service
    if _service is None:
        _service = EmbeddingService()
    return _service


def set_embedding_service(service: EmbeddingService) -> None:
    global _service
    _service = service
