"""Tests for xdl.phash."""
from __future__ import annotations

import hashlib

from PIL import Image

from xdl.phash import (
    _UnionFind,
    compute_dhash,
    compute_sha256,
    dhash_to_hex,
    hamming_distance,
)


def test_compute_sha256():
    data = b"hello world"
    assert compute_sha256(data) == hashlib.sha256(data).hexdigest()


def test_compute_sha256_empty():
    assert compute_sha256(b"") == hashlib.sha256(b"").hexdigest()


def _make_image(size: tuple[int, int], color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", size, color)
    from io import BytesIO

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_noise_image(size: tuple[int, int], seed: int) -> bytes:
    """Create a PNG with random pixel noise so dHash produces non-trivial values."""
    import random

    img = Image.new("RGB", size)
    width, height = size
    random.seed(seed)
    for y in range(height):
        for x in range(width):
            value = random.randint(0, 255)
            img.putpixel((x, y), (value, value, value))
    from io import BytesIO

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_compute_dhash_consistency():
    img = _make_image((64, 64), (100, 150, 200))
    h1 = compute_dhash(img)
    h2 = compute_dhash(img)
    assert h1 is not None
    assert h1 == h2


def test_compute_dhash_different_images():
    h1 = compute_dhash(_make_noise_image((64, 64), seed=1))
    h2 = compute_dhash(_make_noise_image((64, 64), seed=2))
    assert h1 is not None
    assert h2 is not None
    assert h1 != h2


def test_hamming_distance_same():
    a = 0b10101010
    assert hamming_distance(a, a) == 0


def test_hamming_distance_known():
    a = 0b0000
    b = 0b1111
    assert hamming_distance(a, b) == 4


def test_dhash_to_hex_roundtrip():
    h = 0b1010101010101010
    assert int(dhash_to_hex(h), 16) == h


def test_union_find():
    uf = _UnionFind()
    uf.union(1, 2)
    uf.union(2, 3)
    uf.union(4, 5)
    groups = uf.groups()
    assert len(groups) == 2
    assert sorted(list(groups.values()), key=len) == [[4, 5], [1, 2, 3]]


def test_union_find_single_items():
    uf = _UnionFind()
    uf.find(1)
    uf.find(2)
    groups = uf.groups()
    assert len(groups) == 2
    assert 1 in list(groups.values())[0] or 1 in list(groups.values())[1]
