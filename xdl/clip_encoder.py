"""中文 CLIP 模型封装 — 文本和图片的向量编码。

使用 OFA-Sys/chinese-clip-vit-base-patch16 模型，原生中文训练，
首次使用自动从 HuggingFace 下载（约 400MB），缓存在 ~/.cache/huggingface/。
国内自动使用 hf-mirror.com 镜像加速。
"""
from __future__ import annotations

import os
import threading
from io import BytesIO
from typing import Optional

try:
    import numpy as np
except ImportError:
    np = None  # type: ignore[assignment]

# 国内自动使用 HuggingFace 镜像
if not os.environ.get("HF_ENDPOINT"):
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

# 禁用 transformers 后台 safetensors 自动转换线程，避免每次加载都联网请求
os.environ["HF_HUB_DISABLE_AUTO_CONVERSION"] = "1"

MODEL_NAME = "OFA-Sys/chinese-clip-vit-base-patch16"
_model = None
_model_lock = threading.Lock()


def _get_model():
    """懒加载中文 CLIP 模型（线程安全，单例）。"""
    if np is None:
        raise ImportError(
            "numpy is required for CLIP encoding. "
            "Install the AI extras: pip install -e \".[ai]\""
        )
    global _model
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ImportError(
                "sentence-transformers is required for CLIP encoding. "
                "Install the AI extras: pip install -e \".[ai]\""
            ) from exc
        _model = SentenceTransformer(MODEL_NAME)
        # CLIP 默认最大序列长度为 77；显式设置可消除
        # "Asking to truncate to max_length but no maximum length is provided" 警告。
        _model.max_seq_length = 77
        if hasattr(_model, "tokenizer") and _model.tokenizer is not None:
            _model.tokenizer.model_max_length = 77
        return _model


def encode_text(text: str) -> bytes:
    """将中文/英文文本编码为 CLIP 向量，返回序列化的 float32 bytes。"""
    model = _get_model()
    vec = model.encode(text, normalize_embeddings=True)
    return vec.astype(np.float32).tobytes()


def encode_image(data: bytes) -> Optional[bytes]:
    """将图片 bytes 编码为 CLIP 向量，返回序列化的 float32 bytes。
    如果不是有效图片则返回 None。
    """
    try:
        from PIL import Image
        img = Image.open(BytesIO(data)).convert("RGB")
        model = _get_model()
        vec = model.encode(img, normalize_embeddings=True)
        return vec.astype(np.float32).tobytes()
    except Exception:
        return None


def cosine_similarity(a: bytes, b: bytes) -> float:
    """计算两个序列化向量的余弦相似度。"""
    if np is None:
        raise ImportError(
            "numpy is required for cosine similarity. "
            "Install the AI extras: pip install -e \".[ai]\""
        )
    va = np.frombuffer(a, dtype=np.float32)
    vb = np.frombuffer(b, dtype=np.float32)
    return float(np.dot(va, vb))


def cosine_similarity_batch(query_vec: bytes, embeddings: list[bytes]) -> np.ndarray:
    """Batch cosine similarity: one query vector vs many stored vectors.

    Stacks all *embedings* into a single (N, D) float32 matrix and computes
    ``matrix @ query`` in a single BLAS call — far faster than N individual
    ``np.dot`` invocations. Vectors are already L2-normalized at encode time
    (``normalize_embeddings=True``), so the dot product IS the cosine.
    """
    if np is None:
        raise ImportError(
            "numpy is required for cosine similarity. "
            "Install the AI extras: pip install -e \".[ai]\""
        )
    if not embeddings:
        return np.zeros(0, dtype=np.float32)
    q = np.frombuffer(query_vec, dtype=np.float32)
    # Stack into (N, D) matrix. frombuffer on each row returns a read-only
    # view; np.stack copies into a contiguous writable array.
    mat = np.stack([np.frombuffer(e, dtype=np.float32) for e in embeddings])
    return mat @ q
