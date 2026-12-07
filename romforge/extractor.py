from __future__ import annotations

from .scanner import scan_bytes
from .codec import CharacterMap
from .utils import read_binary, save_json


def extract_file(
    input_path: str,
    output_json: str,
    encodings: list[str],
    min_chars: int = 4,
    charmap: CharacterMap | None = None,
    start: int = 0,
    end: int | None = None,
    max_entries: int | None = None,
) -> int:
    data = read_binary(input_path)
    if start < 0 or start > len(data):
        raise ValueError("Start offset is outside the input file.")
    stop = len(data) if end is None else end
    if stop < start or stop > len(data):
        raise ValueError("End offset must be greater than start and within the file.")

    entries = scan_bytes(data[start:stop], encodings, min_chars, charmap, start)
    if max_entries is not None:
        entries = entries[:max_entries]

    document = {
        "format": "romforge-text-v1",
        "source": input_path,
        "source_size": len(data),
        "entries": [
            {
                "id": entry.id,
                "offset": entry.offset,
                "max_bytes": entry.byte_length,
                "terminator": None,
                "encoding": entry.encoding,
                "original_text": entry.decoded_text,
                "translated_text": entry.decoded_text,
            }
            for entry in entries
        ],
    }
    save_json(output_json, document)
    return len(entries)
