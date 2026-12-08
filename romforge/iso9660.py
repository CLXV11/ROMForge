from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator
import os


SECTOR_SIZE = 2048
MAX_DIRECTORY_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class ISOEntry:
    path: str
    name: str
    is_directory: bool
    extent_sector: int
    size: int
    flags: int
    joliet: bool = False

    @property
    def multi_extent(self) -> bool:
        return bool(self.flags & 0x80)


def _both_endian_u32(record: bytes, offset: int, label: str) -> int:
    if offset + 8 > len(record):
        raise ValueError(f"Truncated ISO9660 {label} field.")
    little = int.from_bytes(record[offset:offset + 4], "little")
    big = int.from_bytes(record[offset + 4:offset + 8], "big")
    if little != big:
        raise ValueError(f"Invalid ISO9660 {label}: endian copies disagree.")
    return little


def _decode_identifier(raw: bytes, joliet: bool) -> str:
    if raw == b"\x00":
        return "."
    if raw == b"\x01":
        return ".."
    if joliet:
        if len(raw) % 2:
            raise ValueError("Odd-length UCS-2BE identifier in Joliet directory.")
        name = raw.decode("utf-16-be", errors="strict")
    else:
        name = raw.decode("ascii", errors="replace")
    if ";" in name:
        name = name.rsplit(";", 1)[0]
    return name.rstrip(".")


class ISO9660Image:
    """Read-only ISO9660/Joliet directory reader with safe single-file extraction."""

    def __init__(self, image_path: str | Path):
        self.image_path = Path(image_path)
        if not self.image_path.is_file():
            raise ValueError(f"ISO image not found: {self.image_path}")
        self.image_size = self.image_path.stat().st_size
        if self.image_size < 17 * SECTOR_SIZE:
            raise ValueError("File is too small to contain an ISO9660 volume descriptor.")
        self.joliet = False
        self.volume_id = ""
        self.volume_space_size = 0
        self.root_extent = 0
        self.root_size = 0
        self._read_volume_descriptors()

    def _read_at(self, handle, offset: int, size: int) -> bytes:
        if offset < 0 or size < 0 or offset + size > self.image_size:
            raise ValueError("ISO9660 record points outside the image.")
        handle.seek(offset)
        data = handle.read(size)
        if len(data) != size:
            raise ValueError("Unexpected end of ISO image.")
        return data

    def _read_volume_descriptors(self) -> None:
        primary = None
        joliet = None
        with self.image_path.open("rb") as handle:
            for sector in range(16, 16 + 64):
                block = self._read_at(handle, sector * SECTOR_SIZE, SECTOR_SIZE)
                if block[1:6] != b"CD001" or block[6] != 1:
                    if sector == 16:
                        raise ValueError("Missing ISO9660 CD001 volume descriptor.")
                    continue
                descriptor_type = block[0]
                if descriptor_type == 255:
                    break
                if descriptor_type == 1:
                    primary = block
                elif descriptor_type == 2 and block[88:91] in (b"%/@", b"%/C", b"%/E"):
                    joliet = block
        descriptor = joliet or primary
        if descriptor is None:
            raise ValueError("No supported ISO9660 primary or Joliet descriptor found.")
        self.joliet = descriptor is joliet
        if self.joliet:
            raw_id = descriptor[40:72].decode("utf-16-be", errors="replace")
        else:
            raw_id = descriptor[40:72].decode("ascii", errors="replace")
        self.volume_id = raw_id.strip(" " + chr(0))
        self.volume_space_size = _both_endian_u32(descriptor, 80, "volume space size")
        if self.volume_space_size <= 0 or self.volume_space_size * SECTOR_SIZE > self.image_size:
            raise ValueError("Declared ISO volume size exceeds the available image data.")
        logical_block_size = int.from_bytes(descriptor[128:130], "little")
        if logical_block_size != SECTOR_SIZE:
            raise ValueError(f"Unsupported logical block size: {logical_block_size}.")
        root_record = descriptor[156:190]
        if len(root_record) < 34 or root_record[0] < 34:
            raise ValueError("Invalid root directory record in volume descriptor.")
        self.root_extent = _both_endian_u32(root_record, 2, "root extent") + root_record[1]
        self.root_size = _both_endian_u32(root_record, 10, "root directory size")
        volume_bytes = self.volume_space_size * SECTOR_SIZE
        if self.root_extent * SECTOR_SIZE + self.root_size > volume_bytes:
            raise ValueError("Root directory extends beyond the declared ISO volume.")

    def _directory_records(self, extent: int, size: int) -> Iterator[tuple[str, bool, int, int, int]]:
        if size > MAX_DIRECTORY_BYTES:
            raise ValueError("Directory exceeds the 64 MiB safety limit.")
        if extent < 0 or extent * SECTOR_SIZE + size > self.volume_space_size * SECTOR_SIZE:
            raise ValueError("Directory extent exceeds the declared ISO volume.")
        with self.image_path.open("rb") as handle:
            data = self._read_at(handle, extent * SECTOR_SIZE, size)
        cursor = 0
        while cursor < len(data):
            record_length = data[cursor]
            if record_length == 0:
                cursor = ((cursor // SECTOR_SIZE) + 1) * SECTOR_SIZE
                continue
            if record_length < 34 or cursor + record_length > len(data):
                raise ValueError(f"Malformed directory record at byte {cursor}.")
            if cursor // SECTOR_SIZE != (cursor + record_length - 1) // SECTOR_SIZE:
                raise ValueError(f"Directory record crosses a logical sector at byte {cursor}.")
            record = data[cursor:cursor + record_length]
            name_length = record[32]
            name_end = 33 + name_length
            if name_end > len(record):
                raise ValueError("Directory identifier exceeds its record.")
            raw_name = record[33:name_end]
            name = _decode_identifier(raw_name, self.joliet)
            flags = record[25]
            child_extent = _both_endian_u32(record, 2, "file extent") + record[1]
            child_size = _both_endian_u32(record, 10, "file size")
            if child_extent * SECTOR_SIZE + child_size > self.volume_space_size * SECTOR_SIZE:
                raise ValueError(f"ISO entry {name!r} points outside the declared volume.")
            if name not in (".", ".."):
                yield name, bool(flags & 0x02), child_extent, child_size, flags
            cursor += record_length

    def list_entries(self, include_directories: bool = True) -> list[ISOEntry]:
        results: list[ISOEntry] = []
        visited: set[tuple[int, int]] = set()

        def walk(directory_path: str, extent: int, size: int, depth: int) -> None:
            if depth > 32:
                raise ValueError("ISO directory nesting exceeds 32 levels.")
            key = (extent, size)
            if key in visited:
                return
            visited.add(key)
            for name, is_dir, child_extent, child_size, flags in self._directory_records(extent, size):
                path = f"{directory_path}/{name}" if directory_path else name
                entry = ISOEntry(path, name, is_dir, child_extent, child_size, flags, self.joliet)
                if include_directories or not is_dir:
                    results.append(entry)
                if is_dir:
                    walk(path, child_extent, child_size, depth + 1)

        walk("", self.root_extent, self.root_size, 0)
        return sorted(results, key=lambda item: (not item.is_directory, item.path.casefold()))

    def find(self, iso_path: str) -> ISOEntry:
        wanted = iso_path.replace("\\", "/").strip("/")
        if not wanted or any(part in ("", ".", "..") for part in wanted.split("/")):
            raise ValueError("Provide a valid ISO-relative file path.")
        for entry in self.list_entries(include_directories=True):
            if entry.path.casefold() == wanted.casefold():
                return entry
        raise ValueError(f"Path not found in ISO: {iso_path}")

    def extract_file(self, iso_path: str, output_path: str | Path) -> int:
        entry = self.find(iso_path)
        if entry.is_directory:
            raise ValueError("The selected ISO path is a directory, not a file.")
        if entry.multi_extent:
            raise ValueError("Multi-extent ISO files are not supported; extraction refused.")
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        source_offset = entry.extent_sector * SECTOR_SIZE
        remaining = entry.size
        try:
            with self.image_path.open("rb") as source, output.open("xb") as target:
                source.seek(source_offset)
                while remaining:
                    chunk = source.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError("Unexpected end of ISO while extracting file.")
                    target.write(chunk)
                    remaining -= len(chunk)
        except FileExistsError:
            raise ValueError(f"Refusing to overwrite existing output: {output}") from None
        except Exception:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return entry.size
