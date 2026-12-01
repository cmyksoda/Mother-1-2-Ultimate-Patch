#!/usr/bin/env python3
"""Build src/data/m2-eb-townmap-*.bin: EarthBound's town-map touch-ups (banner lettering, label signs) for the GBA maps.

Usage: make-eb-townmap.py JP_SNES_ROM [EB_SNES_ROM] [GBA_ROM]
EB_SNES_ROM defaults to bin/eb.smc and GBA_ROM to bin/m12fresh.gba (the unpatched game).
It prints the armips lines for src/m2-eb-sprites.asm.

The GBA banners are the SNES pictures' cells shifted by a fixed offset with a palette index remap, and the GBA
signs are the SNES signs cropped from row 7 down with the same kind of remap. Both remaps are learned from the
Japanese art against the GBA art, then every pixel where EarthBound differs from Japanese is carried over.
"""
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "src" / "data"

SNES_MAPS = {  # six compressed blobs each: 0x40 palette bytes, a 32x32 tilemap, 512 tiles
    "jp": [0x2030FD, 0x205875, 0x207676, 0x2092D8, 0x20BD13, 0x20D776],
    "eb": [0x2021A8, 0x204920, 0x206721, 0x208379, 0x20ADB4, 0x20C7F1],
}
SNES_SIGNS = {"jp": (0x21D7E2, 0x21E159), "eb": (0x21EA50, 0x21F44C)}  # OBJ tile stream, table of 23 sign layouts
GBA_MAP_TABLE = 0x720F48     # six 16-byte entries; +0 points at the picture: 30x20 raw 4bpp cells, row-major
GBA_SPRITE_TABLE = 0x7172E0  # 32-byte entries: +0x0C frame lists, +0x10 sheet, +0x15 frames, +0x19/+0x1A frame size
FREE_SPACE = 0xCE0000        # untouched in the unpatched game and in every current branch

# Banner name -> (GBA map, SNES map, SNES row minus GBA row, GBA banner rows, GBA banner columns); SNES column = GBA column + 1
BANNERS = {"threed": (2, 2, 2, range(0, 4), range(1, 10)), "scaraba": (5, 4, 1, range(1, 19), range(2, 12))}
# Sign name -> (GBA sprite, SNES sign layout); the GBA frame is the SNES sign from row 7 down
SAME_SIZE = {"food-bun": (0x2C8, 2), "food-burger": (0x2C9, 0), "food-menu": (0x2CA, 4), "shop": (0x2C7, 6), "threed": (0x2CF, 11)}
WIDER = {"hospital": (0x2C3, 5), "dept-store": (0x2C6, 7)}  # EarthBound's signs are 40 pixels wide
EARTHBOUND_ONLY = {"shop", "hospital"}  # censorship-type edits; the rest is lettering that matches the shared English script
RELOCATED = {"dept-store"}              # the old sheet (6 tiles) is too small; HOSPITAL's (12 tiles) is not
SIGN_TOP, WIDER_COLUMNS, WIDER_ROWS = 7, 5, 2
BLOCK_SIZE = 0x48            # frame lists of a 2-piece sprite: two piece lists, frame table, steps, loop, header


def eb_decompress(rom, offset):
    """EarthBound's own LZ-style compression (run, fill, increment and back-reference commands)."""
    out, p = bytearray(), offset
    while rom[p] != 0xFF:
        b = rom[p]
        p += 1
        command, length = b >> 5, (b & 0x1F) + 1
        if command == 7:
            command, length = (b >> 2) & 7, ((b & 3) << 8 | rom[p]) + 1
            p += 1
        if command == 0:
            out += rom[p:p + length]
            p += length
        elif command == 1:
            out += bytes([rom[p]]) * length
            p += 1
        elif command == 2:
            out += bytes(rom[p + i % 2] for i in range(length * 2))
            p += 2
        elif command == 3:
            out += bytes((rom[p] + i) & 255 for i in range(length))
            p += 1
        else:
            start = rom[p] << 8 | rom[p + 1]
            p += 2
            for i in range(length):
                value = out[start - i] if command == 6 else out[start + i]
                out.append(int(f"{value:08b}"[::-1], 2) if command == 5 else value)
    return bytes(out)


def snes_tile(data, n):
    """One 4bpp planar tile as 8 rows of 8 pixels."""
    rows = []
    for y in range(8):
        planes = data[n * 32 + 2 * y], data[n * 32 + 2 * y + 1], data[n * 32 + 16 + 2 * y], data[n * 32 + 17 + 2 * y]
        rows.append([sum(((p >> (7 - x)) & 1) << i for i, p in enumerate(planes)) for x in range(8)])
    return rows


def snes_picture_cell(blob, row, col):
    """The 8x8 pixels a cell of the SNES picture shows, flips applied."""
    entry = int.from_bytes(blob[0x40 + 2 * (row * 32 + col):][:2], "little")
    tile = snes_tile(blob[0x840:], entry & 0x3FF)
    if entry & 0x4000:
        tile = [r[::-1] for r in tile]
    return tile[::-1] if entry & 0x8000 else tile


def snes_sign(rom, kind, layout):
    """A sign as {(x, y): index}: the layout's pieces (x, y, tile, attribute, 16x16 flag) drawn from the OBJ tiles."""
    stream, table = SNES_SIGNS[kind]
    sheet = eb_decompress(rom, stream)
    a = 0x210000 + int.from_bytes(rom[table + 2 * layout:][:2], "little")
    pixels = {}
    while True:
        y, tile, _, x, flags = rom[a:a + 5]
        a += 5
        size = 2 if flags & 1 else 1
        for ty in range(size):
            for tx in range(size):
                for py, row in enumerate(snes_tile(sheet, tile + tx + 16 * ty)):
                    for px, value in enumerate(row):
                        if value:
                            pixels[(x + tx * 8 + px, y + ty * 8 + py)] = value
        if flags & 0x80:
            return pixels


class Tiles:
    """Raw 4bpp tiles of the GBA ROM (left pixel in the low nibble) as a pixel grid; tiles are row-major."""

    def __init__(self, rom, offset, columns, rows, stride=None):
        self.offset, self.columns, self.rows, self.stride = offset, columns, rows, stride or columns
        self.px = [[0] * (columns * 8) for _ in range(rows * 8)]
        for r in range(rows):
            for c in range(columns):
                base = offset + 32 * (r * self.stride + c)
                for y in range(8):
                    for x in range(8):
                        byte = rom[base + 4 * y + x // 2]
                        self.px[r * 8 + y][c * 8 + x] = byte >> 4 if x & 1 else byte & 15

    def tile_bytes(self, row, col):
        out = bytearray()
        for y in range(8):
            line = self.px[row * 8 + y][col * 8:col * 8 + 8]
            out += bytes(line[x] | line[x + 1] << 4 for x in range(0, 8, 2))
        return bytes(out)

    def changed_span(self, rom):
        """(offset, bytes) from the first to the last tile that differs from the ROM, or None."""
        tiles = [(self.offset + 32 * (r * self.stride + c), self.tile_bytes(r, c)) for r in range(self.rows) for c in range(self.columns)]
        dirty = [(o, b) for o, b in tiles if rom[o:o + 32] != b]
        if not dirty:
            return None
        first, last = dirty[0][0], dirty[-1][0] + 32
        data = bytearray(rom[first:last])
        for o, b in dirty:
            data[o - first:o - first + 32] = b
        return first, bytes(data)


def learn_remap(pairs):
    """SNES index -> GBA index, by majority over (SNES, GBA) pixel pairs where both are drawn."""
    votes = {}
    for snes, gba in pairs:
        if snes and gba:
            votes.setdefault(snes, Counter())[gba] += 1
    return {s: c.most_common(1)[0][0] for s, c in votes.items()}


def banner_spans(jp, eb, gba):
    """Changed banner tiles as [(offset, 32 bytes)], the SNES cells of both ROMs having been compared cell by cell."""
    out = []
    for gba_map, snes_map, shift, rows, columns in BANNERS.values():
        blobs = [eb_decompress(rom, SNES_MAPS[kind][snes_map]) for rom, kind in ((jp, "jp"), (eb, "eb"))]
        picture = Tiles(gba, int.from_bytes(gba[GBA_MAP_TABLE + 16 * gba_map:][:4], "little") - 0x8000000, 30, 20)
        cells = [(r, c, [snes_picture_cell(b, r + shift, c + 1) for b in blobs]) for r in rows for c in columns]
        remap = learn_remap((j[y][x], picture.px[r * 8 + y][c * 8 + x]) for r, c, (j, _) in cells for y in range(8) for x in range(8))
        for r, c, (japanese, earthbound) in cells:
            for y, x in [(y, x) for y in range(8) for x in range(8) if japanese[y][x] != earthbound[y][x]]:
                if picture.px[r * 8 + y][c * 8 + x] == remap[japanese[y][x]]:  # the GBA art may have retouched it
                    picture.px[r * 8 + y][c * 8 + x] = remap[earthbound[y][x]]
        tiles = [(picture.offset + 32 * (r * 30 + c), picture.tile_bytes(r, c)) for r in rows for c in columns]
        out += [(o, b) for o, b in tiles if gba[o:o + 32] != b]
    return out


class Sprite:
    """A GBA sprite's sheet: frames side by side, each w x h pixels."""

    def __init__(self, rom, sprite):
        self.entry = GBA_SPRITE_TABLE + 32 * sprite
        self.header = int.from_bytes(rom[self.entry + 0x0C:][:4], "little") - 0x8000000
        offset = int.from_bytes(rom[self.entry + 0x10:][:4], "little") - 0x8000000
        frames, self.width, self.height = rom[self.entry + 0x15], rom[self.entry + 0x19], rom[self.entry + 0x1A]
        self.tiles = Tiles(rom, offset, self.width // 8, self.height // 8, self.width // 8 * frames)


def wider_frame_lists(rom, sprite):
    """The 2-piece sprite's frame lists with a 32x16 and an 8x16 piece (40x16) in both lists, in place."""
    start = sprite.header - (BLOCK_SIZE - 8)
    block = bytearray(rom[start:start + BLOCK_SIZE])
    first_tile = int.from_bytes(block[4:6], "little") & 0x3FF
    for list_start, tile in ((0, first_tile), (16, first_tile + 6)):
        block[list_start:list_start + 16] = (
            bytes([0xF0, 0x40, 0xFC, 0x81]) + (0x2000 | tile).to_bytes(2, "little") + bytes(2)
            + bytes([0xF0, 0x80, 0x1C, 0x00]) + (0x2000 | tile + 4).to_bytes(2, "little") + bytes(2))
    return start, bytes(block)


def sign_changes(jp, eb, gba):
    """(same-size sheets, wider signs) with each sheet's changed span; the wider ones also get frame lists and a new sheet."""
    layouts = {**SAME_SIZE, **WIDER}
    signs = {kind: {n: snes_sign(rom, kind, layout) for n, (_, layout) in layouts.items()} for kind, rom in (("jp", jp), ("eb", eb))}
    sprites = {n: Sprite(gba, sprite) for n, (sprite, _) in layouts.items()}
    remap = learn_remap((signs["jp"][n].get((x, y + SIGN_TOP), 0), s.tiles.px[y][x])
                        for n, s in sprites.items() for y in range(s.height) for x in range(s.width))
    same = {}
    for name in SAME_SIZE:
        japanese, earthbound, grid = signs["jp"][name], signs["eb"][name], sprites[name].tiles.px
        for x, y in set(japanese) | set(earthbound):
            before, after = japanese.get((x, y), 0), earthbound.get((x, y), 0)
            if before != after and grid[y - SIGN_TOP][x] == remap.get(before, 0):  # the GBA art may have retouched it
                grid[y - SIGN_TOP][x] = remap[after] if after else 0
        same[name] = sprites[name].tiles.changed_span(gba)
    wider = {}
    for name in WIDER:
        sheet = Tiles(gba, 0, WIDER_COLUMNS, WIDER_ROWS)
        for y in range(WIDER_ROWS * 8):
            for x in range(WIDER_COLUMNS * 8):
                value = signs["eb"][name].get((x, y + SIGN_TOP), 0)
                sheet.px[y][x] = remap[value] if value else 0
        wider[name] = (sprites[name], b"".join(sheet.tile_bytes(r, c) for r in range(WIDER_ROWS) for c in range(WIDER_COLUMNS)))
    return same, wider


def org(offset):
    return f".org 0x8{offset:06X}"


def main():
    paths = [sys.argv[1], *(sys.argv[2:3] or [REPO / "bin" / "eb.smc"]), *(sys.argv[3:4] or [REPO / "bin" / "m12fresh.gba"])]
    jp, eb, gba = (Path(p).read_bytes() for p in paths)
    same, wider = sign_changes(jp, eb, gba)
    both, earthbound = [], []  # armips lines for both editions / for EarthBound's only

    def emit(key, kind, offset, data, note=""):
        (DATA / f"m2-eb-townmap-{key}-{kind}.bin").write_bytes(data)
        line = f'{org(offset)} :: .incbin "data/m2-eb-townmap-{key}-{kind}.bin"'
        (earthbound if key in EARTHBOUND_ONLY else both).append(line + (f" //{note}" if note else ""))

    banners = banner_spans(jp, eb, gba)
    (DATA / "m2-eb-townmap-banners.bin").write_bytes(b"".join(data for _, data in banners))
    for i, (offset, _) in enumerate(banners):
        note = "  //Banner lettering: THREEK->THREED, SCARABI->SCARABA" if i == 0 else ""
        both.append(f'{org(offset)} :: .incbin "data/m2-eb-townmap-banners.bin", {32 * i}, 32{note}')
    notes = {"food-bun": "FOOD signs get capital O's", "threed": "'to THREEK' sign becomes 'to THREED'", "shop": "DRUG sign becomes SHOP"}
    for key, (offset, data) in same.items():
        emit(key, "sign", offset, data, notes.get(key, ""))

    notes = {"dept-store": "DEPT. sign becomes DEPT STORE, a wider sign", "hospital": "Red cross sign becomes HOSPITAL, a wider sign"}
    for key, (sprite, sheet) in wider.items():
        lines = earthbound if key in EARTHBOUND_ONLY else both
        emit(key, "sign", FREE_SPACE if key in RELOCATED else sprite.tiles.offset, sheet, notes[key])
        emit(key, "frames", *wider_frame_lists(gba, sprite))
        if key in RELOCATED:
            lines.append(f"{org(sprite.entry + 0x10)} :: dw 0x8{FREE_SPACE:06X}")
        else:
            lines.append(f"{org(sprite.entry + 0x15)} :: db 1")
        lines.append(f"{org(sprite.entry + 0x19)} :: db {WIDER_COLUMNS * 8}, {WIDER_ROWS * 8}")

    print("\n".join([*both, ".ifndef m12_edition_mother", *earthbound, ".endif"]))


if __name__ == "__main__":
    main()
