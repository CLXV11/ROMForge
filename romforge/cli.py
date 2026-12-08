from __future__ import annotations

import argparse
import sys

from . import __version__
from .codec import CharacterMap
from .extractor import extract_file
from .integrity import compare_files, file_integrity
from .iso9660 import ISO9660Image
from .repacker import repack_file
from .scanner import scan_bytes
from .utils import parse_int, read_binary, save_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="romforge",
        description="Game-image inspection, text extraction, translation, and safe binary patching.",
        epilog="Safety: original images are never overwritten. ISO extraction is read-only; repacking only changes explicit fixed-size slots.",
    )
    parser.add_argument("--version", action="version", version=f"ROMForge {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="Find readable strings and print exact offsets.")
    scan.add_argument("input")
    scan.add_argument("--encoding", nargs="+", choices=["ascii", "utf-16le", "custom"], default=["ascii", "utf-16le"])
    scan.add_argument("--min-chars", type=int, default=4)
    scan.add_argument("--charmap")
    scan.add_argument("--start", type=parse_int, default=0)
    scan.add_argument("--end", type=parse_int)
    scan.add_argument("--json", dest="json_output")

    extract = sub.add_parser("extract", help="Export scan results to an editable JSON file.")
    extract.add_argument("input")
    extract.add_argument("-o", "--output", default="translations.json")
    extract.add_argument("--encoding", nargs="+", choices=["ascii", "utf-16le", "custom"], default=["ascii", "utf-16le"])
    extract.add_argument("--min-chars", type=int, default=4)
    extract.add_argument("--charmap")
    extract.add_argument("--start", type=parse_int, default=0)
    extract.add_argument("--end", type=parse_int)
    extract.add_argument("--max-entries", type=int)

    repack = sub.add_parser("repack", help="Patch translated strings into fixed-size slots.")
    repack.add_argument("input")
    repack.add_argument("translations")
    repack.add_argument("-o", "--output", default="output_patched.bin")
    repack.add_argument("--charmap")
    repack.add_argument("--padding-byte", type=parse_int, default=0)
    repack.add_argument("--allow-truncate", action="store_true",
                        help="Unsafe: truncate overflowing text to fit. Strict mode is the default.")

    iso_list = sub.add_parser("iso-list", help="List files and directories in an ISO9660/Joliet image.")
    iso_list.add_argument("image")
    iso_list.add_argument("--files-only", action="store_true")

    iso_extract = sub.add_parser("iso-extract", help="Extract one file from an ISO9660/Joliet image.")
    iso_extract.add_argument("image")
    iso_extract.add_argument("iso_path", help="Path inside the ISO, for example DATA/TEXT.BIN")
    iso_extract.add_argument("-o", "--output", required=True)

    hash_cmd = sub.add_parser("hash", help="Calculate streaming MD5, SHA-1, and SHA-256 checksums.")
    hash_cmd.add_argument("input")

    compare = sub.add_parser("compare", help="Compare two files and report the first differing byte.")
    compare.add_argument("first")
    compare.add_argument("second")

    return parser


def _load_charmap(path: str | None) -> CharacterMap | None:
    return CharacterMap.from_file(path) if path else None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "iso-list":
            image = ISO9660Image(args.image)
            print(f"Volume: {image.volume_id or '(unnamed)'}")
            print(f"Format: {'Joliet' if image.joliet else 'ISO9660'}")
            print(f"Image size: {image.image_size:,} bytes")
            entries = image.list_entries(include_directories=not args.files_only)
            for entry in entries:
                kind = "DIR " if entry.is_directory else "FILE"
                print(f"{kind}  {entry.size:>12,}  LBA {entry.extent_sector:>8}  {entry.path}")
            print(f"\n{len(entries)} entr(y/ies)")
            return 0

        if args.command == "iso-extract":
            image = ISO9660Image(args.image)
            size = image.extract_file(args.iso_path, args.output)
            print(f"Extracted {args.iso_path} ({size:,} bytes) -> {args.output}")
            return 0

        if args.command == "hash":
            info = file_integrity(args.input)
            print(f"File:   {info['path']}")
            print(f"Size:   {info['size']:,} bytes")
            print(f"MD5:    {info['md5']}")
            print(f"SHA-1:  {info['sha1']}")
            print(f"SHA256: {info['sha256']}")
            return 0

        if args.command == "compare":
            result = compare_files(args.first, args.second)
            if result["identical"]:
                print("IDENTICAL: files match byte-for-byte.")
                return 0
            print("DIFFERENT: files do not match.")
            print(f"First differing offset: 0x{result['first_difference']:X}")
            print(f"Sizes: {result['size_a']:,} vs {result['size_b']:,} bytes")
            return 1

        charmap = _load_charmap(getattr(args, "charmap", None))

        if args.command == "scan":
            data = read_binary(args.input)
            end = len(data) if args.end is None else args.end
            if args.start < 0 or end < args.start or end > len(data):
                raise ValueError("Invalid scan range.")
            entries = scan_bytes(data[args.start:end], args.encoding, args.min_chars, charmap, args.start)
            for entry in entries:
                print(f"[{entry.encoding}] {entry.id}  offset=0x{entry.offset:X}  bytes={entry.byte_length}")
                print(f"  HEX:  {entry.raw_hex}")
                print(f"  TEXT: {entry.decoded_text!r}")
            print(f"\nFound {len(entries)} readable sequence(s).")
            if args.json_output:
                save_json(args.json_output, {"format": "romforge-scan-v1", "entries": [e.as_dict() for e in entries]})
                print(f"Saved scan report: {args.json_output}")
            return 0

        if args.command == "extract":
            if args.max_entries is not None and args.max_entries < 1:
                raise ValueError("--max-entries must be positive.")
            count = extract_file(
                args.input, args.output, args.encoding, args.min_chars, charmap,
                args.start, args.end, args.max_entries
            )
            print(f"Exported {count} entries to {args.output}")
            return 0

        if args.command == "repack":
            count, warnings = repack_file(
                args.input, args.translations, args.output, charmap,
                args.padding_byte, strict=not args.allow_truncate
            )
            print(f"Patched {count} fixed-size slot(s) into: {args.output}")
            for warning in warnings:
                print(f"WARNING: {warning}")
            return 0 if not warnings else 2

    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    parser.error("Unknown command.")
    return 2
