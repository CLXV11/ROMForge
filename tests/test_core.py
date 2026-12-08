import json
import tempfile
import unittest
from pathlib import Path

from romforge.scanner import scan_bytes
from romforge.repacker import repack_file


class ROMForgeTests(unittest.TestCase):
    def test_ascii_and_utf16_scan_offsets(self):
        data = b"xxHELLO\xFF" + "WORLD".encode("utf-16le")
        found = scan_bytes(data, ["ascii", "utf-16le"], min_chars=4)
        self.assertTrue(any(x.offset == 0 and x.decoded_text == "xxHELLO" for x in found))
        self.assertTrue(any(x.offset == 8 and x.decoded_text == "WORLD" for x in found))

    def test_repack_preserves_file_size_and_rejects_overflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.bin"
            translations = Path(tmp) / "translations.json"
            output = Path(tmp) / "patched.bin"
            source.write_bytes(b"HELLO\x00TAIL")
            translations.write_text(json.dumps({
                "entries": [{
                    "id": "ascii-0", "offset": 0, "max_bytes": 5,
                    "terminator": None, "encoding": "ascii",
                    "original_text": "HELLO", "translated_text": "HI"
                }]
            }), encoding="utf-8")
            count, warnings = repack_file(str(source), str(translations), str(output))
            self.assertEqual(count, 1)
            self.assertFalse(warnings)
            self.assertEqual(output.stat().st_size, source.stat().st_size)
            self.assertEqual(output.read_bytes(), bytes([72, 73, 0, 32, 32, 32, 32, 32, 32]))

    def test_terminator_is_written_immediately_after_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.bin"
            translations = Path(tmp) / "translations.json"
            output = Path(tmp) / "patched.bin"
            source.write_bytes(b"HELLO!!!!")
            translations.write_text(json.dumps({
                "entries": [{
                    "id": "slot", "offset": 0, "max_bytes": 9,
                    "terminator": 0, "encoding": "ascii",
                    "original_text": "HELLO!!!!", "translated_text": "HI"
                }]
            }), encoding="utf-8")
            count, warnings = repack_file(
                str(source), str(translations), str(output), padding_byte=0x20
            )
            self.assertEqual(count, 1)
            self.assertFalse(warnings)
            self.assertEqual(output.read_bytes(), bytes([72, 73, 0, 32, 32, 32, 32, 32, 32]))

    def test_overflow_is_not_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.bin"
            translations = Path(tmp) / "translations.json"
            output = Path(tmp) / "patched.bin"
            source.write_bytes(b"ABCD")
            translations.write_text(json.dumps({
                "entries": [{
                    "id": "slot", "offset": 0, "max_bytes": 4,
                    "terminator": None, "encoding": "ascii",
                    "original_text": "ABCD", "translated_text": "TOO-LONG"
                }]
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                repack_file(str(source), str(translations), str(output))
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(), b"ABCD")


if __name__ == "__main__":
    unittest.main()
