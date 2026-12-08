import tempfile
import unittest
from pathlib import Path

from romforge.iso9660 import ISO9660Image
from romforge.integrity import compare_files, file_integrity


def both32(value):
    return value.to_bytes(4, "little") + value.to_bytes(4, "big")


def both16(value):
    return value.to_bytes(2, "little") + value.to_bytes(2, "big")


def directory_record(name, extent, size, flags=0):
    encoded = name if isinstance(name, bytes) else name.encode("ascii")
    length = 33 + len(encoded) + (1 if len(encoded) % 2 == 0 else 0)
    record = bytearray(length)
    record[0] = length
    record[1] = 0
    record[2:10] = both32(extent)
    record[10:18] = both32(size)
    record[25] = flags
    record[28:32] = both16(1)
    record[32] = len(encoded)
    record[33:33 + len(encoded)] = encoded
    return bytes(record)


def make_iso(path):
    image = bytearray(24 * 2048)
    root_extent, file_extent = 20, 21
    root_data = directory_record(b"\x00", root_extent, 2048, 2)
    root_data += directory_record(b"\x01", root_extent, 2048, 2)
    root_data += directory_record("HELLO.TXT;1", file_extent, 5)
    image[root_extent * 2048:root_extent * 2048 + len(root_data)] = root_data
    image[file_extent * 2048:file_extent * 2048 + 5] = b"HELLO"

    pvd = bytearray(2048)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    pvd[40:48] = b"TESTDISC"
    pvd[80:88] = both32(24)
    pvd[128:132] = both16(2048)
    root_record = directory_record(b"\x00", root_extent, 2048, 2)
    pvd[156:156 + len(root_record)] = root_record
    image[16 * 2048:17 * 2048] = pvd

    terminator = bytearray(2048)
    terminator[0] = 255
    terminator[1:6] = b"CD001"
    terminator[6] = 1
    image[17 * 2048:18 * 2048] = terminator
    path.write_bytes(image)


class ISO9660Tests(unittest.TestCase):
    def test_list_and_extract_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            iso = root / "sample.iso"
            output = root / "hello.txt"
            make_iso(iso)
            reader = ISO9660Image(iso)
            self.assertEqual(reader.volume_id, "TESTDISC")
            entries = reader.list_entries()
            self.assertTrue(any(e.path == "HELLO.TXT" and e.size == 5 for e in entries))
            self.assertEqual(reader.extract_file("hello.txt", output), 5)
            self.assertEqual(output.read_bytes(), b"HELLO")

    def test_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            iso, output = root / "sample.iso", root / "out.bin"
            make_iso(iso)
            output.write_bytes(b"KEEP")
            with self.assertRaises(ValueError):
                ISO9660Image(iso).extract_file("HELLO.TXT", output)
            self.assertEqual(output.read_bytes(), b"KEEP")

    def test_integrity_and_compare(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a, b = root / "a.bin", root / "b.bin"
            a.write_bytes(b"abcdef")
            b.write_bytes(b"abcxef")
            info = file_integrity(a)
            self.assertEqual(info["size"], 6)
            result = compare_files(a, b)
            self.assertFalse(result["identical"])
            self.assertEqual(result["first_difference"], 3)


if __name__ == "__main__":
    unittest.main()
