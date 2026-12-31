<div align="center">

# ROMForge

### Binary Text Intelligence for Classic Game Files

![Version](https://img.shields.io/badge/version-1.1.0-blue)

**Package version: 1.1.0** (`pyproject.toml`).

**Scan · Extract · Translate · Patch**

A modular, safety-first Python toolkit for inspecting readable text in classic console game binaries and applying fixed-slot translations without modifying the original image.

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Termux%20%7C%20Linux-3A7D44?style=flat-square)](https://termux.dev/)
[![Dependencies](https://img.shields.io/badge/Dependencies-Standard%20Library-555555?style=flat-square)](#requirements)
[![License](https://img.shields.io/badge/License-MIT-6C5CE7?style=flat-square)](LICENSE)

</div>

---

## Overview

ROMForge is a command-line toolkit for ROM/ISO text research and controlled binary patching. It is designed for Android Termux and standard Python 3 environments. It uses the Python standard library only.

The first release focuses on **fixed-size text slots**. It does not claim to understand every game-specific archive, compression format, script virtual machine, or pointer table.

### Core capabilities

| Module | Responsibility |
|---|---|
| `scanner.py` | Detect ASCII, UTF-16LE, and custom byte-mapped text runs |
| `extractor.py` | Export scan results into an editable, structured JSON document |
| `repacker.py` | Apply translations to explicit byte ranges with strict size checks |
| `codec.py` | Standard encodings and custom one-byte character maps |
| `utils.py` | Safe file I/O, JSON handling, offset parsing, and hex previews |

## Safety model

ROMForge is deliberately conservative.

- The source file is read-only from ROMForge's perspective.
- Repacking always writes to a new path and refuses to overwrite an existing file.
- Every patch has an explicit offset and maximum byte capacity.
- Encoded byte count is checked before a patch is applied.
- Overflowing entries are skipped and reported in strict mode.
- Overlapping patch ranges are rejected.
- The final patch length must exactly equal the declared slot size.
- The output file retains the original file size.

**Important:** A string discovered by scanning is not automatically proven to be a valid game text field. Inspect the binary structure and test in an emulator before using a patched image.

## Requirements

- Android with Termux, or Linux/macOS/Windows with Python 3.10+
- No `pip install` dependencies
- Sufficient free storage for the input image and a separate patched copy

## Installation — Termux

```bash
pkg update
pkg install python git -y
git clone https://github.com/CLXV11/ROMForge.git
cd ROMForge
python -m romforge --help
```

If you downloaded the source ZIP instead of cloning:

```bash
unzip ROMForge-main.zip
cd ROMForge-main
python -m romforge --help
```

## Quick start

### 1. Scan a game image

```bash
python -m romforge scan game.iso --encoding ascii utf-16le --min-chars 4
```

Limit the scan to a known region:

```bash
python -m romforge scan game.bin --start 0x10000 --end 0x80000
```

Save a machine-readable scan report:

```bash
python -m romforge scan game.iso --json scan-report.json
```

### 2. Extract editable translation JSON

```bash
python -m romforge extract game.iso -o translations.json --encoding ascii utf-16le
```

The generated document contains entries similar to:

```json
{
  "id": "ascii-00001000",
  "offset": 4096,
  "max_bytes": 12,
  "terminator": null,
  "encoding": "ascii",
  "original_text": "NEW GAME",
  "translated_text": "NEW GAME"
}
```

Edit only `translated_text` unless you have independently verified the offset, encoding, and slot size.

### 3. Repack the translations

```bash
python -m romforge repack game.iso translations.json -o game_patched.iso
```

Choose a different padding byte:

```bash
python -m romforge repack game.bin translations.json -o game_patched.bin --padding-byte 0x20
```

Strict mode is the default. Entries that exceed their slot are not patched. The command reports warnings and returns exit status `2` when warnings occurred.

The optional `--allow-truncate` flag is intentionally unsafe and should not be used for normal translation work.

## Custom character maps

Some games use proprietary one-byte glyph tables rather than ASCII, UTF-8, or Unicode. Create a JSON map with `decode` and `encode` objects. Keys in `decode` are hexadecimal byte values; values are the corresponding displayed characters. `encode` maps each supported character to a byte value.

Start from [`configs/charmap.example.json`](configs/charmap.example.json), but replace the sample mappings with the actual game's table.

```bash
python -m romforge scan game.bin --encoding custom --charmap configs/charmap.json
python -m romforge extract game.bin -o translations.json --encoding custom --charmap configs/charmap.json
python -m romforge repack game.bin translations.json -o game_patched.bin --charmap configs/charmap.json
```

The example map is only a format demonstration. It is not a universal Arabic encoding. Arabic support requires the game's actual glyph indices, shaping rules, and possibly right-to-left layout handling. A font file alone does not define the binary character map.

## Byte-length rules

The repacker compares the encoded byte sequence against `max_bytes` (minus any declared terminator bytes).

- If the translation fits, the remaining slot is padded with the configured byte.
- If the translation is too long, strict mode skips that entry and reports the exact offset and required/capacity byte counts.
- It never shifts later data to make room.
- It never silently truncates in strict mode.
- It rejects overlapping slots and out-of-file offsets.

A translation that looks shorter on screen may occupy more bytes after encoding. Always measure the encoded representation, not the number of visible characters.

## Pointer tables and game containers

Many games store text pointers separately from text data. Replacing a string with a longer string may require rebuilding the text block and updating every affected pointer. Other formats may use compression, checksums, alignment, script opcodes, archive indexes, or platform-specific headers.

ROMForge v1 does **not** update pointer tables, decompress/recompress archives, or parse proprietary containers. Its architecture keeps scanning, encoding, extraction, and patch application separate so future format-specific parsers can be added without replacing the core patch engine.

Do not use fixed-slot patching on a pointer-based or compressed text block unless the slot boundaries and all related metadata have been verified.

## Project layout

```text
ROMForge/
├── romforge/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── codec.py
│   ├── extractor.py
│   ├── repacker.py
│   ├── scanner.py
│   └── utils.py
├── configs/
│   └── charmap.example.json
├── tests/
│   └── test_core.py
├── LICENSE
├── README.md
└── .gitignore
```

## Tests

Run the built-in tests without installing anything:

```bash
python -m unittest discover -s tests -v
```

## Current limitations

- ASCII and UTF-16LE scanning is heuristic, not a complete game-script parser.
- UTF-16LE detection currently targets printable ASCII-range code units.
- Custom maps are one byte per character; multi-byte and stateful encodings are not implemented.
- No automatic detection of compression, pointer tables, checksums, or archive formats.
- No guarantee that a scanned string is safe to patch until its surrounding binary structure is understood.

## Development direction

Potential extension points:

1. Platform-specific container readers (PS1, PS2, PSP).
2. Pointer-table discovery and relocation strategies.
3. Game-specific compression adapters.
4. Multi-byte custom encodings and glyph-layout metadata.
5. Patch manifests, before/after validation, and binary diff reports.
6. A guided workflow for identifying verified text slots.

## License

MIT. See [LICENSE](LICENSE).

---

<div align="center">

**ROMForge — Inspect the bytes. Respect the structure.**

Maintained by [CLXV11](https://github.com/CLXV11)

</div>


## New in ROMForge 1.1.0 — ISO inspection and integrity

ROMForge now includes a read-only ISO9660/Joliet directory reader and single-file extractor.

```bash
python -m romforge iso-list game.iso
python -m romforge iso-list game.iso --files-only
python -m romforge iso-extract game.iso DATA/TEXT.BIN -o TEXT.BIN
python -m romforge hash game.iso
python -m romforge compare original.iso patched.iso
```

The ISO reader parses primary ISO9660 descriptors and Joliet supplementary descriptors, walks directory records, validates extents against the image size, limits directory recursion and memory use, and refuses to overwrite extraction targets. Multi-extent files are explicitly rejected rather than partially extracted.

The integrity commands stream file data in chunks and report MD5, SHA-1, SHA-256, or the first byte offset where two files differ.

**Scope boundary:** this does not rebuild an ISO, update directory extents, parse PS2/PSP-specific archives, decompress game assets, or relocate pointer tables. Those require format-specific implementations and dedicated fixtures. ISO support means reading the disc filesystem, not understanding every game format stored inside it.

Python 3.10 or newer is required.
