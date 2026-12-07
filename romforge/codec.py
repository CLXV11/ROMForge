from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .utils import load_json


@dataclass
class CharacterMap:
    decode_map: dict[int, str]
    encode_map: dict[str, int]

    @classmethod
    def from_file(cls, path: str | Path) -> "CharacterMap":
        raw = load_json(path)
        if not isinstance(raw, dict):
            raise ValueError("Character map root must be a JSON object.")
        decode_raw = raw.get("decode", {})
        encode_raw = raw.get("encode", {})
        if not isinstance(decode_raw, dict) or not isinstance(encode_raw, dict):
            raise ValueError("'decode' and 'encode' must be JSON objects.")

        decode: dict[int, str] = {}
        for key, value in decode_raw.items():
            try:
                byte = int(str(key).removeprefix("0x"), 16)
            except ValueError as exc:
                raise ValueError(f"Invalid byte key in decode map: {key}") from exc
            if not 0 <= byte <= 255 or not isinstance(value, str) or len(value) == 0:
                raise ValueError(f"Invalid decode mapping: {key}: {value!r}")
            decode[byte] = value

        encode: dict[str, int] = {}
        for char, value in encode_raw.items():
            if not isinstance(char, str) or len(char) != 1:
                raise ValueError(f"Encode-map keys must be one character: {char!r}")
            byte = int(str(value), 0) if isinstance(value, str) else int(value)
            if not 0 <= byte <= 255:
                raise ValueError(f"Encoded byte out of range for {char!r}")
            encode[char] = byte
        if not decode and not encode:
            raise ValueError("Character map contains no mappings.")
        return cls(decode, encode)

    def decode(self, data: bytes) -> str:
        return "".join(self.decode_map.get(byte, "�") for byte in data)

    def encode(self, text: str) -> bytes:
        missing = sorted(set(text) - self.encode_map.keys())
        if missing:
            printable = ", ".join(repr(char) for char in missing)
            raise ValueError(f"Characters missing from custom map: {printable}")
        return bytes(self.encode_map[char] for char in text)


def decode_bytes(data: bytes, encoding: str, charmap: CharacterMap | None = None) -> str:
    if encoding == "custom":
        if charmap is None:
            raise ValueError("Custom encoding requires --charmap.")
        return charmap.decode(data)
    try:
        return data.decode(encoding, errors="strict")
    except (LookupError, UnicodeDecodeError) as exc:
        raise ValueError(f"Cannot decode bytes using {encoding}: {exc}") from exc


def encode_text(text: str, encoding: str, charmap: CharacterMap | None = None) -> bytes:
    if encoding == "custom":
        if charmap is None:
            raise ValueError("Custom encoding requires --charmap.")
        return charmap.encode(text)
    try:
        return text.encode(encoding, errors="strict")
    except (LookupError, UnicodeEncodeError) as exc:
        raise ValueError(f"Cannot encode text using {encoding}: {exc}") from exc
