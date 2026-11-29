#!/usr/bin/env python3
"""
Generate a placeholder assets/icon.ico from scratch using only stdlib.

Produces a valid 256×256 + 48×48 + 32×32 + 16×16 ICO file with
a gradient background and the Arabic letter ل centered in white.

Run:  python scripts/gen-icon.py
Output: assets/icon.ico
"""
import struct
import os
import math

ASSETS_DIR = os.path.join(os.path.dirname(__file__), '..', 'assets')
os.makedirs(ASSETS_DIR, exist_ok=True)
ICO_PATH = os.path.join(ASSETS_DIR, 'icon.ico')


def rgba(r: int, g: int, b: int, a: int = 255) -> bytes:
    return bytes([b, g, r, a])  # BGRA for BMP DIB


def lerp_color(c1: tuple, c2: tuple, t: float) -> tuple:
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def draw_char_lam(pixels: list, size: int) -> None:
    """
    Paint a simplified Arabic 'ل' (lam) glyph by drawing lines
    directly into the pixels grid. Each pixel is a 4-tuple (r,g,b,a).
    """
    s = size
    cx = s // 2
    # Vertical stroke: thick, centered slightly right
    stroke_w = max(2, s // 14)
    stem_x = cx + s // 10
    stem_top = s // 5
    stem_bot = s * 3 // 4
    for y in range(stem_top, stem_bot + 1):
        for dx in range(-stroke_w, stroke_w + 1):
            x = stem_x + dx
            if 0 <= x < s:
                pixels[y * s + x] = (255, 255, 255, 255)
    # Horizontal base extending left from stem bottom
    base_y = stem_bot
    base_left = s // 5
    for yy in range(base_y - stroke_w, base_y + stroke_w + 1):
        for x in range(base_left, stem_x + 1):
            if 0 <= yy < s:
                pixels[yy * s + x] = (255, 255, 255, 255)
    # Small upward curve at left end (dot suggestion)
    curve_x = base_left
    for dy in range(0, stroke_w * 3):
        yy = base_y - dy
        x = curve_x - dy // 2
        if 0 <= yy < s and 0 <= x < s:
            for dx in range(-stroke_w, stroke_w + 1):
                if 0 <= x + dx < s:
                    pixels[yy * s + (x + dx)] = (255, 255, 255, 255)


def make_bmp_dib(size: int) -> bytes:
    """Return raw BMP DIB (BITMAPINFOHEADER + pixel data) for an icon image."""
    s = size
    # Build pixel grid: deep-purple → teal gradient
    C1 = (30, 10, 80)   # top-left colour
    C2 = (0, 160, 160)  # bottom-right colour
    pixels = []
    for y in range(s):
        for x in range(s):
            t = (x + (s - 1 - y)) / (2 * (s - 1)) if s > 1 else 0
            r, g, b = lerp_color(C1, C2, t)
            # Rounded-corner mask: zero alpha outside circle
            dist = math.sqrt((x - s / 2 + 0.5) ** 2 + (y - s / 2 + 0.5) ** 2)
            a = 255 if dist <= s * 0.46 else 0
            pixels.append((r, g, b, a))

    draw_char_lam(pixels, s)

    # BITMAPINFOHEADER (40 bytes) — height negative means top-down in full BMP,
    # but ICO DIBs use *positive* height = 2× real height (XOR + AND masks).
    bih = struct.pack(
        '<IiiHHIIiiII',
        40,       # biSize
        s,        # biWidth
        s * 2,    # biHeight (doubled for ICO convention)
        1,        # biPlanes
        32,       # biBitCount (BGRA)
        0,        # biCompression (BI_RGB)
        0,        # biSizeImage
        0,        # biXPelsPerMeter
        0,        # biYPelsPerMeter
        0,        # biClrUsed
        0,        # biClrImportant
    )

    # XOR mask: pixel rows bottom-up
    xor_rows = []
    for y in range(s - 1, -1, -1):
        row = b''
        for x in range(s):
            r, g, b, a = pixels[y * s + x]
            row += bytes([b, g, r, a])
        xor_rows.append(row)
    xor_data = b''.join(xor_rows)

    # AND mask: 1-bit per pixel, row-padded to 4 bytes, bottom-up
    # For 32-bit DIBs the AND mask is usually all zeros (fully visible).
    row_bytes = (s + 31) // 32 * 4
    and_data = bytes(row_bytes * s)

    return bih + xor_data + and_data


def build_ico(sizes: list) -> bytes:
    """Assemble a multi-resolution ICO file."""
    n = len(sizes)
    # ICO header: 6 bytes
    header = struct.pack('<HHH', 0, 1, n)

    # Build DIB data for each size
    dibs = [make_bmp_dib(s) for s in sizes]

    # Directory entries come after the 6-byte header + n*16-byte entries
    dir_offset = 6 + n * 16
    entries = b''
    offset = dir_offset
    for i, s in enumerate(sizes):
        dib = dibs[i]
        w = 0 if s == 256 else s   # 0 means 256 in ICO format
        h = 0 if s == 256 else s
        entries += struct.pack(
            '<BBBBHHII',
            w, h,    # width, height (0 = 256)
            0,       # color count (0 for 32-bit)
            0,       # reserved
            1,       # color planes
            32,      # bit count
            len(dib),
            offset,
        )
        offset += len(dib)

    return header + entries + b''.join(dibs)


if __name__ == '__main__':
    ico_bytes = build_ico([256, 48, 32, 16])
    with open(ICO_PATH, 'wb') as f:
        f.write(ico_bytes)
    print(f'icon written → {ICO_PATH}  ({len(ico_bytes):,} bytes)')
