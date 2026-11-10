"""On-device photo analysis with open-source models (runs inside the monthly Fargate job).

- Scene embedding: jina-clip-v1 (Apache-2.0) via fastembed/ONNX. Text queries are embedded
  with the same model by the search API, so "kids at the beach" matches beach photos.
- Faces: InsightFace buffalo_l (SCRFD detector + ArcFace). Model weights are licensed for
  non-commercial use only; fine for a family archive.

Models are baked into the image under $MODELS_DIR at build time; nothing is downloaded at run time.
"""
from __future__ import annotations

import os
import warnings

import numpy as np
from PIL import Image

# InsightFace calls a scikit-image function that's being renamed; harmless, but it prints once per face found
warnings.filterwarnings("ignore", message=r".*`estimate` is deprecated", category=FutureWarning)

MODELS_DIR = os.environ.get("MODELS_DIR", "/opt/models")
EMBED_MODEL = os.environ.get("EMBED_MODEL", "jinaai/jina-clip-v1")
FACES_ENABLED = os.environ.get("FACES_ENABLED", "true") == "true"
MIN_FACE_WIDTH = float(os.environ.get("MIN_FACE_WIDTH", "0.035"))  # fraction of image width
MIN_FACE_SCORE = float(os.environ.get("MIN_FACE_SCORE", "0.6"))
MAX_FACES = 20

_embedder = None
_faces = None


def _one_thread_per_model() -> None:
    """Previews run one worker process per CPU, so each model should use one thread: by default ONNX Runtime gives
    every model a thread per CPU, and with several workers they all fight over the same CPUs."""
    try:
        import onnxruntime as ort
    except ImportError:
        return
    if getattr(ort.InferenceSession, "_keepsake_one_thread", False):
        return
    real_init = ort.InferenceSession.__init__

    def init(self, path_or_bytes, sess_options=None, providers=None, provider_options=None, **kw):
        if sess_options is None:
            sess_options = ort.SessionOptions()
            sess_options.intra_op_num_threads = 1
            sess_options.inter_op_num_threads = 1
        real_init(self, path_or_bytes, sess_options, providers, provider_options, **kw)

    ort.InferenceSession.__init__ = init
    ort.InferenceSession._keepsake_one_thread = True


def _load() -> None:
    global _embedder, _faces
    _one_thread_per_model()
    if _embedder is None:
        from fastembed import ImageEmbedding

        _embedder = ImageEmbedding(EMBED_MODEL, cache_dir=f"{MODELS_DIR}/fastembed", threads=1, local_files_only=True)
    if FACES_ENABLED and _faces is None:
        from insightface.app import FaceAnalysis

        _faces = FaceAnalysis(name="buffalo_l", root=f"{MODELS_DIR}/insightface",
                              allowed_modules=["detection", "recognition"], providers=["CPUExecutionProvider"])
        _faces.prepare(ctx_id=-1, det_size=(640, 640))


def _round(v) -> list[float]:
    v = np.asarray(v, dtype=np.float32)
    v = v / (np.linalg.norm(v) or 1.0)
    return [round(float(x), 5) for x in v]


def analyze(img: Image.Image) -> dict:
    """img: RGB, already rotated upright (the preview). Returns {"embedding": [...], "faces": [...]}."""
    _load()
    out: dict = {"embedding": _round(next(iter(_embedder.embed([img]))))}
    faces = []
    if _faces is not None:
        w, h = img.size
        for f in _faces.get(np.asarray(img)[:, :, ::-1]):  # insightface wants BGR
            x1, y1, x2, y2 = (float(v) for v in f.bbox)
            x1, y1, x2, y2 = max(x1, 0), max(y1, 0), min(x2, w), min(y2, h)
            if f.det_score < MIN_FACE_SCORE or (x2 - x1) / w < MIN_FACE_WIDTH:
                continue
            faces.append({
                "box": {"left": round(x1 / w, 4), "top": round(y1 / h, 4),
                        "width": round((x2 - x1) / w, 4), "height": round((y2 - y1) / h, 4)},
                "score": round(float(f.det_score), 3),
                "embedding": _round(f.normed_embedding),
            })
        faces.sort(key=lambda f: f["box"]["width"] * f["box"]["height"], reverse=True)
    out["faces"] = faces[:MAX_FACES]
    return out
