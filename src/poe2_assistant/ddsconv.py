"""Converts Path of Building's DDS atlas textures (.dds.zst) to PNG for the browser tree view.

Current PoB ships tree art as zstd-compressed DDS texture arrays instead of webp atlases, which
browsers cannot read. Decompression uses the zstd.dll from PoB's own runtime (via ctypes, no new
dependencies); the BC1/BC2/BC3 blocks are decoded here in pure Python. BC7 atlases (frames and
backgrounds) are not decoded yet: conversion fails cleanly and the canvas falls back to its
vector circles, as before.

PNG writing is hand-rolled on top of zlib (stdlib), one IDAT per atlas.
"""
import ctypes
import math
import os
import struct
import zlib


class DdsError(RuntimeError):
    pass


# DXGI formats: 71/72 BC1, 73/74 BC2, 75/76 BC3 (UNORM / SRGB variants decode the same)
_BC = {71: 1, 72: 1, 73: 2, 74: 2, 75: 3, 76: 3}
_LEGACY = {b"DXT1": 1, b"DXT3": 2, b"DXT5": 3}
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


def _load_zstd(dll_path: str):
    try:
        lib = ctypes.WinDLL(dll_path) if os.name == "nt" else ctypes.CDLL(dll_path)
    except OSError as e:
        raise DdsError(f"Cannot load zstd library {dll_path}: {e}") from None
    lib.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong
    lib.ZSTD_getFrameContentSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.ZSTD_decompress.restype = ctypes.c_size_t
    lib.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    lib.ZSTD_isError.restype = ctypes.c_uint
    lib.ZSTD_isError.argtypes = [ctypes.c_size_t]
    return lib


def _get_zstd(dll_path: str | None):
    if dll_path and os.path.isfile(dll_path):
        return _load_zstd(dll_path)
    raise DdsError("zstd library not found (expected in PoB's runtime folder).")


def decompress_zstd(data: bytes, dll_path: str | None) -> bytes:
    lib = _get_zstd(dll_path)
    size = lib.ZSTD_getFrameContentSize(data, len(data))
    if size == 0 or size >= 2 ** 64 - 1:
        raise DdsError("zstd frame has unknown content size.")
    dst = ctypes.create_string_buffer(size)
    n = lib.ZSTD_decompress(dst, size, data, len(data))
    if lib.ZSTD_isError(n):
        raise DdsError("zstd decompression failed.")
    return dst.raw[:n]


def _rgb565(c: int) -> tuple[int, int, int]:
    r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def _color_block(block: bytes, off: int, always_four: bool):
    """One 565 color block: returns (colors[4], alphas[4])."""
    c0, c1, bits = struct.unpack_from("<HHI", block, off)
    colors = [_rgb565(c0), _rgb565(c1)]
    if always_four or c0 > c1:
        colors.append(tuple((2 * colors[0][i] + colors[1][i]) // 3 for i in range(3)))
        colors.append(tuple((colors[0][i] + 2 * colors[1][i]) // 3 for i in range(3)))
        alphas = [255, 255, 255, 255]
    else:
        colors.append(tuple((colors[0][i] + colors[1][i]) // 2 for i in range(3)))
        colors.append((0, 0, 0))
        alphas = [255, 255, 255, 0]
    return colors, alphas, bits


def decode_bc(block: bytes, off: int, kind: int):
    """Decodes one 4x4 block; returns a list of 16 (r,g,b,a) tuples."""
    if kind == 1:
        colors, alphas, bits = _color_block(block, off, False)
    elif kind == 2:  # BC2: explicit 4-bit alpha, then a four-color block
        colors, _, bits = _color_block(block, off + 8, True)
        abits = int.from_bytes(block[off:off + 8], "little")
        return [(*colors[(bits >> (2 * i)) & 3], (((abits >> (4 * i)) & 15) * 17)) for i in range(16)]
    else:  # BC3: interpolated alpha, then a four-color block
        a0, a1 = block[off], block[off + 1]
        abits = int.from_bytes(block[off + 2:off + 8], "little")
        if a0 > a1:
            atab = [a0, a1] + [((8 - i) * a0 + (i - 1) * a1) // 7 for i in range(2, 8)]
        else:
            atab = [a0, a1] + [((6 - i) * a0 + (i - 1) * a1) // 5 for i in range(2, 6)] + [0, 255]
        colors, _, bits = _color_block(block, off + 8, True)
        return [(*colors[(bits >> (2 * i)) & 3], atab[(abits >> (3 * i)) & 7]) for i in range(16)]
    return [(*colors[(bits >> (2 * i)) & 3], alphas[(bits >> (2 * i)) & 3]) for i in range(16)]


class Atlas:
    def __init__(self, data: bytes):
        if data[:4] != b"DDS ":
            raise DdsError("Not a DDS file.")
        self.h, self.w = struct.unpack_from("<II", data, 12)
        fourcc = data[84:88]
        self.offset = 128
        if fourcc == b"DX10":
            dxgi, _dim, _misc, self.slices, _alpha = struct.unpack_from("<IIIII", data, 128)
            self.offset = 148
            kind = _BC.get(dxgi)
            if not kind:
                raise DdsError(f"Unsupported DXGI format {dxgi} (BC7 is not decoded yet).")
        else:
            self.slices = 1
            kind = _LEGACY.get(fourcc)
            if not kind:
                raise DdsError(f"Unsupported DDS format {fourcc!r}.")
        self.kind = kind
        self.block_bytes = 8 if kind == 1 else 16
        self.data = data

    def slice_rgba(self, index: int) -> bytes:
        w, h = self.w, self.h
        bw, bh = (w + 3) // 4, (h + 3) // 4
        per_slice = bw * bh * self.block_bytes
        base = self.offset + index * per_slice
        if base + per_slice > len(self.data):
            raise DdsError(f"Slice {index} outside the atlas data.")
        out = bytearray(w * h * 4)
        for by in range(bh):
            for bx in range(bw):
                px = decode_bc(self.data, base + (by * bw + bx) * self.block_bytes, self.kind)
                for i, (r, g, b, a) in enumerate(px):
                    x, y = bx * 4 + i % 4, by * 4 + i // 4
                    if x < w and y < h:
                        o = (y * w + x) * 4
                        out[o:o + 4] = bytes((r, g, b, a))
        return bytes(out)


def write_png(path: str, w: int, h: int, rgba: bytes) -> None:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xffffffff)

    raw = b"".join(b"\x00" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(png)
    os.replace(tmp, path)


def convert(src_path: str, dst_path: str, dll_path: str | None = None,
            slices: list[int] | None = None, cols: int | None = None) -> tuple[int, int]:
    """Converts one .dds.zst atlas to a PNG grid of the given slices (0-based, in order).

    Returns (width, height) of the PNG. Raises DdsError for unsupported formats (BC7)."""
    with open(src_path, "rb") as f:
        raw = f.read()
    if raw[:4] == _ZSTD_MAGIC:
        raw = decompress_zstd(raw, dll_path)
    atlas = Atlas(raw)
    todo = list(range(atlas.slices)) if slices is None else [s for s in slices if 0 <= s < atlas.slices]
    if not todo:
        raise DdsError("No slices to convert.")
    cols = cols or math.ceil(math.sqrt(len(todo)))
    rows = math.ceil(len(todo) / cols)
    W, H = cols * atlas.w, rows * atlas.h
    canvas = bytearray(W * H * 4)
    for pos, idx in enumerate(todo):
        tile = atlas.slice_rgba(idx)
        ox, oy = (pos % cols) * atlas.w, (pos // cols) * atlas.h
        for y in range(atlas.h):
            src_row = tile[y * atlas.w * 4:(y + 1) * atlas.w * 4]
            dst_off = ((oy + y) * W + ox) * 4
            canvas[dst_off:dst_off + len(src_row)] = src_row
    os.makedirs(os.path.dirname(dst_path) or ".", exist_ok=True)
    write_png(dst_path, W, H, bytes(canvas))
    return W, H
