from __future__ import annotations

import hashlib
from pathlib import Path


def file_integrity(path: str | Path, chunk_size: int = 1024 * 1024) -> dict[str, str | int]:
    """Return size and stable cryptographic digests without loading the file into memory."""
    if chunk_size < 4096:
        raise ValueError("chunk_size must be at least 4096 bytes.")
    target = Path(path)
    if not target.is_file():
        raise ValueError(f"File not found: {target}")
    sha256 = hashlib.sha256()
    sha1 = hashlib.sha1()
    md5 = hashlib.md5()
    size = 0
    with target.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            size += len(chunk)
            sha256.update(chunk)
            sha1.update(chunk)
            md5.update(chunk)
    return {"path": str(target), "size": size, "md5": md5.hexdigest(),
            "sha1": sha1.hexdigest(), "sha256": sha256.hexdigest()}


def compare_files(first: str | Path, second: str | Path, chunk_size: int = 1024 * 1024) -> dict[str, int | bool]:
    """Compare two files byte-for-byte and report the first differing offset."""
    a, b = Path(first), Path(second)
    if not a.is_file() or not b.is_file():
        raise ValueError("Both comparison paths must be existing files.")
    first_difference = -1
    compared = 0
    equal = True
    with a.open("rb") as left, b.open("rb") as right:
        while True:
            x = left.read(chunk_size)
            y = right.read(chunk_size)
            if not x and not y:
                break
            limit = min(len(x), len(y))
            if equal and x[:limit] != y[:limit]:
                for index, (u, v) in enumerate(zip(x[:limit], y[:limit])):
                    if u != v:
                        first_difference = compared + index
                        break
                equal = False
            if equal and len(x) != len(y):
                first_difference = compared + limit
                equal = False
            compared += limit
    return {"identical": equal, "first_difference": first_difference,
            "size_a": a.stat().st_size, "size_b": b.stat().st_size}
