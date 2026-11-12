"""Text embeddings for search: the same open-source model the archiver used for the photos."""
from __future__ import annotations

import math

from store.settings import EMBED_MODEL, MODELS_DIR

_text_model = None


def embed_text(text: str) -> list[float]:
    global _text_model
    if _text_model is None:  # loaded on first search, then reused while the Lambda stays warm
        from fastembed import TextEmbedding

        _text_model = TextEmbedding(EMBED_MODEL, cache_dir=f"{MODELS_DIR}/fastembed", local_files_only=True)
    vec = next(iter(_text_model.embed([text[:300]])))
    norm = math.sqrt(sum(float(x) * float(x) for x in vec)) or 1.0
    return [float(x) / norm for x in vec]
