#!/usr/bin/env python3
"""Download model weights at image build time so nothing is fetched at run time.

    fetch_models.py image faces   # archiver image: scene (image side) + faces
    fetch_models.py text          # search Lambda image: scene (text side), int8-quantized into $MODELS_DIR/text-int8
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
    # int8 weights: 4x smaller (550 -> 140 MB) so a cold search Lambda loads it quickly, and it ranks photos almost
    # exactly like the full model (cosine 0.98-0.99 between the two). The full model is removed afterwards.
    import shutil

    from fastembed import TextEmbedding
    from onnxruntime.quantization import QuantType, quantize_dynamic

    cache = f"{MODELS_DIR}/fastembed"
    full = TextEmbedding(EMBED_MODEL, cache_dir=cache)
    ref = next(iter(full.embed(["a test"])))
    src = Path(full.model._model_dir)
    out = Path(MODELS_DIR, "text-int8")
    (out / "onnx").mkdir(parents=True, exist_ok=True)
    for f in src.glob("*.json"):
        shutil.copy(f.resolve(), out / f.name)
    quantize_dynamic(str((src / "onnx" / "text_model.onnx").resolve()), str(out / "onnx" / "text_model.onnx"),
                     weight_type=QuantType.QInt8)
    small = TextEmbedding(EMBED_MODEL, cache_dir=cache, local_files_only=True, specific_model_path=str(out))
    vec = next(iter(small.embed(["a test"])))
    dot = sum(float(a) * float(b) for a, b in zip(ref, vec))
    na = sum(float(a) ** 2 for a in ref) ** 0.5
    nb = sum(float(b) ** 2 for b in vec) ** 0.5
    sim = dot / (na * nb)
    assert sim > 0.97, f"quantized text model drifted too far ({sim:.3f})"
    shutil.rmtree(cache)
    print(f"text model ready (int8), dim {len(vec)}, cosine to full model {sim:.4f}")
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
