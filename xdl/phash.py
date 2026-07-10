"""Perceptual hashing for duplicate detection.

SHA-256 detects byte-identical duplicates; dHash detects visually similar
images (same picture at different resolutions, compression levels, or with
minor edits like watermarks).
"""
from __future__ import annotations

import hashlib
import io
from typing import Optional


def compute_sha256(data: bytes) -> str:
    """Return the 64-character hex SHA-256 digest of *data*."""
    return hashlib.sha256(data).hexdigest()


def compute_dhash(image_bytes: bytes) -> Optional[int]:
    """Compute a dHash perceptual hash (64-bit) for *image_bytes*.

    The image is converted to 9×8 grayscale, then each row compares adjacent
    pixels: left > right → bit 1.  The result is a 64-bit integer.

    Returns ``None`` if the image cannot be decoded (corrupt, unsupported
    format, or Pillow not installed).
    """
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("L").resize((9, 8))
        pixels = list(img.get_flattened_data())
        h = 0
        for row in range(8):
            for col in range(8):
                left = pixels[row * 9 + col]
                right = pixels[row * 9 + col + 1]
                h = (h << 1) | (1 if left > right else 0)
        return h
    except Exception:
        return None


def hamming_distance(a: int, b: int) -> int:
    """Return the Hamming distance (number of differing bits) between two dHash values."""
    return bin(a ^ b).count("1")


def dhash_to_hex(h: int) -> str:
    """Format a dHash integer as a 16-character hex string for display."""
    return f"{h:016x}"


class _UnionFind:
    """Minimal union-find (disjoint set) for grouping transitive near-duplicates."""

    def __init__(self) -> None:
        self._parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        if x not in self._parent:
            self._parent[x] = x
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]  # path compression
            x = self._parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[ra] = rb

    def groups(self) -> dict[int, list[int]]:
        """Return {root: [members]} mapping."""
        out: dict[int, list[int]] = {}
        for x in self._parent:
            r = self.find(x)
            out.setdefault(r, []).append(x)
        return out
