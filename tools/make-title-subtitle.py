#!/usr/bin/env python3
"""Build src/data/m2-title-text-mother.bin: the title's OBJ tile image with the English subtitle.

Usage: make-title-subtitle.py [ROM]   (ROM defaults to bin/m12fresh.gba, the unpatched game)
The Japanese subtitle's tiles are cleared and the text goes into free tiles, drawn with the
dialogue font in the subtitle's colors (palette 1: index 2 fill, index 1 outline).
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TITLE_OBJ_OFFSET = 0x711280  # LZ77 image of the whole OBJ VRAM (1024 tiles)
TILES_PER_ROW = 32           # 2D OBJ mapping

OUTLINE, FILL = 1, 2
LINES = ["GIYGAS", "STRIKES BACK!"]
RIGHT, GAP = 222, 2          # right edge of the widest line; blank rows between lines
FIRST_TILE = 256             # free tiles; the text image is 9 tiles wide and 4 tall from here
IMAGE_WIDTH, IMAGE_HEIGHT = 72, 32
JAPANESE_SUBTITLE_TILES = [t for row in (192, 224) for t in range(row, row + 7)]  # the (R) keeps 199, 200


def lz77_decompress(data):
    size = int.from_bytes(data[1:4], "little")
    out, i = bytearray(), 4
    while len(out) < size:
        flags = data[i]
        i += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if flags & (0x80 >> bit):
                length, distance = (data[i] >> 4) + 3, (((data[i] & 15) << 8) | data[i + 1]) + 1
                i += 2
                for _ in range(length):
                    out.append(out[-distance])
            else:
                out.append(data[i])
                i += 1
    return bytes(out)


def lz77_compress(data):
    """Smallest BIOS LZ77 stream; distance 1 is avoided so VRAM-safe decompression works."""
    n = len(data)
    seen = {}
    longest = [(0, 0)] * n  # (length, distance) of the longest match at each position
    for i in range(n):
        best = (0, 0)
        for j in reversed(seen.get(data[i:i + 3], [])):
            if i - j > 4096:
                break
            if i - j < 2:
                continue
            length = 3
            while length < 18 and i + length < n and data[j + length] == data[i + length]:
                length += 1
            if length > best[0]:
                best = (length, i - j)
                if length == 18:
                    break
        longest[i] = best
        seen.setdefault(data[i:i + 3], []).append(i)

    cost, choice = [0] * (n + 1), [1] * n  # bits to encode the rest: literal 9, match 17
    for i in range(n - 1, -1, -1):
        cost[i] = cost[i + 1] + 9
        for length in range(3, longest[i][0] + 1):
            if cost[i + length] + 17 < cost[i]:
                cost[i], choice[i] = cost[i + length] + 17, length

    tokens, i = [], 0
    while i < n:
        tokens.append((i, choice[i]))
        i += choice[i]
    out = bytearray(b"\x10" + n.to_bytes(3, "little"))
    for k in range(0, len(tokens), 8):
        flags, body = 0, bytearray()
        for bit, (pos, length) in enumerate(tokens[k:k + 8]):
            if length > 1:
                flags |= 0x80 >> bit
                distance = longest[pos][1] - 1
                body += bytes([((length - 3) << 4) | (distance >> 8), distance & 255])
            else:
                body.append(data[pos])
        out.append(flags)
        out += body
    return bytes(out)


def render_line(text):
    """Pixels of `text` in the main font as (x, y), shifted so the top row is y = 0."""
    glyphs = (REPO / "src/data/m2-font-main.bin").read_bytes()
    widths = (REPO / "src/data/m2-widths-main.bin").read_bytes()
    pixels, x = set(), 0
    for ch in text:
        index = ord(ch) - 0x20
        for tile_y in range(2):
            for tile_x in range(2):
                for row in range(8):
                    bits = glyphs[index * 32 + (tile_y * 2 + tile_x) * 8 + row]
                    pixels |= {(x + tile_x * 8 + col, tile_y * 8 + row) for col in range(8) if bits >> col & 1}
        x += widths[index * 2]
    top = min(y for _, y in pixels)
    return {(px, py - top) for px, py in pixels}


def draw_text():
    """Rows of 0/OUTLINE/FILL for both lines, centered on each other, with a 1-pixel outline."""
    lines = [render_line(text) for text in LINES]
    sizes = [(max(x for x, _ in px) + 1, max(y for _, y in px) + 1) for px in lines]
    widest = max(width for width, _ in sizes)
    glyphs, y = set(), 0
    for px, (width, height) in zip(lines, sizes):
        x = widest - width - (widest - width) // 2
        glyphs |= {(x + px_x + 1, y + px_y + 1) for px_x, px_y in px}  # +1 leaves room for the outline
        y += height + GAP
    image = [[0] * IMAGE_WIDTH for _ in range(IMAGE_HEIGHT)]
    for x, y in glyphs:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                image[y + dy][x + dx] = OUTLINE
    for x, y in glyphs:
        image[y][x] = FILL
    return image


def put_tiles(vram, image):
    for y in range(IMAGE_HEIGHT):
        for x in range(0, IMAGE_WIDTH, 2):
            tile = FIRST_TILE + x // 8 + y // 8 * TILES_PER_ROW
            vram[tile * 32 + y % 8 * 4 + x % 8 // 2] = image[y][x] | image[y][x + 1] << 4


def main():
    rom = Path(sys.argv[1] if len(sys.argv) > 1 else REPO / "bin/m12fresh.gba").read_bytes()
    vram = bytearray(lz77_decompress(rom[TITLE_OBJ_OFFSET:]))
    for tile in JAPANESE_SUBTITLE_TILES:
        vram[tile * 32:(tile + 1) * 32] = bytes(32)
    put_tiles(vram, draw_text())
    stream = lz77_compress(bytes(vram))
    assert lz77_decompress(stream) == bytes(vram)
    (REPO / "src/data/m2-title-text-mother.bin").write_bytes(stream)
    print(f"{len(stream)} bytes")


if __name__ == "__main__":
    main()
