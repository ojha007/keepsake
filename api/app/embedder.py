"""The search model's own Lambda: words in, vector out. It reads and writes nothing (its role can only write logs),
so the model never sits next to anyone's photos or passwords. A schedule sends {"warm": true} every few minutes so
the model stays loaded and searches answer in about a second (see store/embeddings.py)."""
from __future__ import annotations

from store import embeddings


def handler(event, _context=None):
    if event.get("warm"):
        embeddings.load()
        return {"warm": True}
    text = str(event.get("text") or "")
    if not text.strip():
        return {"error": "no text"}
    return {"vector": embeddings.embed_local(text)}
