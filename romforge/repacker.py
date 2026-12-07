from __future__ import annotations

from .codec import CharacterMap, encode_text
from .utils import load_json, read_binary, write_new_binary


def repack_file(
    input_path: str,
    translation_json: str,
    output_path: str,
    charmap: CharacterMap | None = None,
    padding_byte: int = 0,
    strict: bool = True,
) -> tuple[int, list[str]]:
    if not 0 <= padding_byte <= 255:
        raise ValueError("Padding byte must be between 0 and 255.")

    source = read_binary(input_path)
    document = load_json(translation_json)
    entries = document.get("entries") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Translation JSON must contain an 'entries' array.")

    patches: list[tuple[int, int, bytes, str]] = []
    warnings: list[str] = []
    occupied: list[tuple[int, int, str]] = []

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"Entry {index} is not an object.")
        try:
            offset = int(entry["offset"])
            max_bytes = int(entry["max_bytes"])
            encoding = str(entry.get("encoding", "ascii"))
            text = str(entry["translated_text"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Entry {index} has missing or invalid fields: {exc}") from exc

        if offset < 0 or max_bytes < 0 or offset + max_bytes > len(source):
            raise ValueError(f"Entry {entry.get('id', index)} points outside the input file.")
        if max_bytes == 0:
            warnings.append(f"{entry.get('id', index)}: skipped zero-byte slot.")
            continue

        terminator = entry.get("terminator")
        term_bytes = b""
        if terminator is not None:
            if isinstance(terminator, int):
                if not 0 <= terminator <= 255:
                    raise ValueError(f"Invalid terminator byte in entry {index}.")
                term_bytes = bytes([terminator])
            elif isinstance(terminator, str):
                term_bytes = bytes.fromhex(terminator.replace(" ", ""))
            else:
                raise ValueError(f"Unsupported terminator format in entry {index}.")
            if len(term_bytes) >= max_bytes:
                raise ValueError(f"Terminator leaves no payload capacity in entry {index}.")

        payload_limit = max_bytes - len(term_bytes)
        encoded = encode_text(text, encoding, charmap)
        if len(encoded) > payload_limit:
            message = (
                f"{entry.get('id', index)} at 0x{offset:X}: encoded text is "
                f"{len(encoded)} bytes; slot capacity is {payload_limit} bytes. Not patched."
            )
            warnings.append(message)
            if strict:
                continue
            encoded = encoded[:payload_limit]

        patch = encoded + bytes([padding_byte]) * (payload_limit - len(encoded)) + term_bytes
        occupied.append((offset, offset + max_bytes, str(entry.get("id", index))))
        patches.append((offset, max_bytes, patch, str(entry.get("id", index))))

    occupied.sort()
    for previous, current in zip(occupied, occupied[1:]):
        if current[0] < previous[1]:
            raise ValueError(
                f"Overlapping slots: {previous[2]} and {current[2]}. "
                "Resolve offsets before repacking."
            )

    output = bytearray(source)
    for offset, max_bytes, patch, _entry_id in patches:
        if len(patch) != max_bytes:
            raise ValueError("Internal safety check failed: patch size differs from slot size.")
        output[offset:offset + max_bytes] = patch

    if not patches:
        raise ValueError("No entries were patched. Check encodings, translations, and byte limits.")

    write_new_binary(input_path, output_path, bytes(output))
    return len(patches), warnings
