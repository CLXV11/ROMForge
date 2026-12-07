from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterator

from .codec import CharacterMap, decode_bytes
from .utils import hex_preview


@dataclass
class ScanEntry:
    id: str
    offset: int
    byte_length: int
    encoding: str
    raw_hex: str
    decoded_text: str

    def as_dict(self) -> dict:
        return asdict(self)


def _is_ascii_printable(byte: int) -> bool:
    return byte in (9, 10, 13) or 32 <= byte <= 126


def _runs_ascii(data: bytes, min_chars: int) -> Iterator[tuple[int, bytes]]:
    start = None
    for index, byte in enumerate(data):
        if _is_ascii_printable(byte):
            if start is None:
                start = index
        elif start is not None:
            chunk = data[start:index]
            if len(chunk) >= min_chars:
                yield start, chunk
            start = None
    if start is not None:
        chunk = data[start:]
        if len(chunk) >= min_chars:
            yield start, chunk


def _runs_utf16le(data: bytes, min_chars: int) -> Iterator[tuple[int, bytes]]:
    # UTF-16LE ASCII-range text: printable byte followed by a zero high byte.
    start = None
    index = 0
    while index + 1 < len(data):
        pair = data[index:index + 2]
        valid = pair[1] == 0 and _is_ascii_printable(pair[0])
        if valid:
            if start is None:
                start = index
            index += 2
        else:
            if start is not None:
                chunk = data[start:index]
                if len(chunk) // 2 >= min_chars:
                    yield start, chunk
                start = None
            index += 1
    if start is not None:
        chunk = data[start:index]
        if len(chunk) // 2 >= min_chars:
            yield start, chunk


def _runs_custom(data: bytes, charmap: CharacterMap, min_chars: int) -> Iterator[tuple[int, bytes]]:
    allowed = set(charmap.decode_map)
    start = None
    for index, byte in enumerate(data):
        if byte in allowed:
            if start is None:
                start = index
        elif start is not None:
            chunk = data[start:index]
            if len(chunk) >= min_chars:
                yield start, chunk
            start = None
    if start is not None:
        chunk = data[start:]
        if len(chunk) >= min_chars:
            yield start, chunk


def scan_bytes(
    data: bytes,
    encodings: list[str] | None = None,
    min_chars: int = 4,
    charmap: CharacterMap | None = None,
    base_offset: int = 0,
) -> list[ScanEntry]:
    if min_chars < 1:
        raise ValueError("min_chars must be at least 1.")
    encodings = encodings or ["ascii", "utf-16le"]
    found: list[ScanEntry] = []
    seen: set[tuple[int, int, str]] = set()

    for encoding in encodings:
        if encoding == "ascii":
            runs = _runs_ascii(data, min_chars)
        elif encoding == "utf-16le":
            runs = _runs_utf16le(data, min_chars)
        elif encoding == "custom":
            if charmap is None:
                raise ValueError("Custom scan requires --charmap.")
            runs = _runs_custom(data, charmap, min_chars)
        else:
            raise ValueError(f"Unsupported scan encoding: {encoding}")

        for offset, raw in runs:
            key = (offset, len(raw), encoding)
            if key in seen:
                continue
            seen.add(key)
            decoded = decode_bytes(raw, encoding, charmap)
            found.append(ScanEntry(
                id=f"{encoding}-{base_offset + offset:08X}",
                offset=base_offset + offset,
                byte_length=len(raw),
                encoding=encoding,
                raw_hex=raw[:24].hex(" ").upper() + (" ..." if len(raw) > 24 else ""),
                decoded_text=decoded,
            ))
    found.sort(key=lambda item: (item.offset, item.encoding))
    return found
