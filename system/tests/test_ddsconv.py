"""DDS atlas decoding (BC1/BC2/BC3) and PNG writing for the tree view. No PoB files needed.

    python -m unittest discover -s tests
"""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import ddsconv  # noqa: E402


def dds_bytes(kind_dxgi, blocks, w=4, h=4, slices=1):
    head = bytearray(148)
    head[0:4] = b"DDS "
    struct.pack_into("<I", head, 12, h)
    struct.pack_into("<I", head, 16, w)
    head[84:88] = b"DX10"
    struct.pack_into("<IIIII", head, 128, kind_dxgi, 3, 0, slices, 0)
    return bytes(head) + blocks


class BcDecode(unittest.TestCase):
    def test_bc1_solid_red(self):
        block = struct.pack("<HHI", 0xF800, 0x001F, 0)  # all indices 0 -> c0
        atlas = ddsconv.Atlas(dds_bytes(71, block))
        px = atlas.slice_rgba(0)
        self.assertEqual(px[:4], bytes((255, 0, 0, 255)))  # 5-bit red expanded by bit replication
        self.assertEqual(len(px), 4 * 4 * 4)

    def test_bc1_two_color_transparent_when_c0_le_c1(self):
        block = struct.pack("<HHI", 0x001F, 0xF800, 3)  # index 3 -> transparent black
        atlas = ddsconv.Atlas(dds_bytes(71, block))
        self.assertEqual(atlas.slice_rgba(0)[:4], bytes((0, 0, 0, 0)))

    def test_bc2_explicit_alpha(self):
        abits = 0
        for i in range(16):
            abits |= 8 << (4 * i)  # alpha 8 -> 136
        block = abits.to_bytes(8, "little") + struct.pack("<HHI", 0x07E0, 0x0000, 0)
        atlas = ddsconv.Atlas(dds_bytes(73, block))
        self.assertEqual(atlas.slice_rgba(0)[:4], bytes((0, 255, 0, 136)))

    def test_bc3_interpolated_alpha(self):
        abits = 1  # first texel alpha index 1 -> a1
        block = bytes((200, 100)) + abits.to_bytes(6, "little") + struct.pack("<HHI", 0xFFFF, 0x0000, 0)
        atlas = ddsconv.Atlas(dds_bytes(75, block))
        self.assertEqual(atlas.slice_rgba(0)[:4], bytes((255, 255, 255, 100)))

    def test_bc7_is_unsupported_not_garbled(self):
        with self.assertRaises(ddsconv.DdsError):
            ddsconv.Atlas(dds_bytes(98, b"\0" * 16))

    def test_png_roundtrip_header(self):
        with tempfile.TemporaryDirectory() as root:
            src = os.path.join(root, "a.dds.zst")
            block = struct.pack("<HHI", 0xF800, 0x001F, 0)
            # convert() expects zstd magic or raw DDS; raw works without the dll
            with open(src, "wb") as f:
                f.write(dds_bytes(71, block))
            dst = os.path.join(root, "a.png")
            w, h = ddsconv.convert(src, dst)
            self.assertEqual((w, h), (4, 4))
            with open(dst, "rb") as f:
                self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
