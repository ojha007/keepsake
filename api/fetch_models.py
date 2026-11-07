#!/usr/bin/env python3
"""Download model weights at image build time so nothing is fetched at run time.

    fetch_models.py image faces   # archiver image: scene (image side) + faces
    fetch_models.py text          # search Lambda image: scene (text side)
"""
import os
import sys
from pathlib import Path

MODELS_DIR = os.environ.get("MODELS_DIR", "/opt/models")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "jinaai/jina-clip-v1")

what = set(sys.argv[1:])
if "image" in what:
    from fastembed import ImageEmbedding

    m = ImageEmbedding(EMBED_MODEL, cache_dir=f"{MODELS_DIR}/fastembed")
    print("image model ready, dim", len(next(iter(m.embed([__import__("PIL.Image", fromlist=["Image"]).new("RGB", (64, 64))])))))
if "text" in what:
    from fastembed import TextEmbedding

    m = TextEmbedding(EMBED_MODEL, cache_dir=f"{MODELS_DIR}/fastembed")
    print("text model ready, dim", len(next(iter(m.embed(["a test"])))))
if "faces" in what:
    from insightface.app import FaceAnalysis

    root = f"{MODELS_DIR}/insightface"
    FaceAnalysis(name="buffalo_l", root=root, allowed_modules=["detection", "recognition"], providers=["CPUExecutionProvider"])
    pack = Path(root, "models", "buffalo_l")
    for f in pack.glob("*.onnx"):  # keep only the detector and the recognizer
        if f.name not in {"det_10g.onnx", "w600k_r50.onnx"}:
            f.unlink()
    for z in Path(root, "models").glob("*.zip"):
        z.unlink()
    print("face models ready:", sorted(p.name for p in pack.iterdir()))
