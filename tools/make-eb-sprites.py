#!/usr/bin/env python3
"""Build src/data/m2-eb-*.bin: EarthBound's sprite touch-ups, ported into the GBA sprite sheets and the credits photo.

Usage: make-eb-sprites.py JP_SNES_ROM [EB_SNES_ROM] [GBA_ROM]
EB_SNES_ROM defaults to bin/eb.smc and GBA_ROM to bin/m12fresh.gba (the unpatched game).
It prints the .org lines for src/m2-eb-sprites.asm.

Each GBA sheet is the SNES sheet with the same pixels, apart from a fixed x shift and a palette
index remap. The remap is learned from the Japanese sheet against the original GBA art, then every
pixel where EarthBound differs from the Japanese sheet is carried over, unless the GBA sheet no
longer shows the Japanese pixel there (src/data/m2-runaway-five.bin already redrew those).
"""
import collections
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "src" / "data"
SNES_GROUP_TABLE = {"jp": 0x2F6541, "eb": 0x2F133F}  # 464 groups of 25 bytes: 9-byte header, 8 sheet pointers
GBA_SPRITE_TABLE = 0x7172E0                           # 32-byte entries; +0x10 sheet pointer, +0x15 frames, +0x19/+0x1A frame size
# Data that src/m2-localize.asm already writes over the original game, which the pixels below must build on
UPSTREAM = [(0x74D4BC, DATA / "m2-runaway-five.bin"), (0x8906A0, DATA / "m2-chaos-photo-tiles.bin")]

# The ending's Chaos Theater photo (picture 5) has two Runaway Five sprites baked in: tiles, 16-color BG palettes, 32x32 tilemap
PHOTO_TILES, PHOTO_PALETTES, PHOTO_TILEMAP = 0x8906A0, 0x8A3220, 0x8A82A0
NPC_PALETTE = 0x69C98C  # the GBA's NPC sprite palette: the SNES one, 3 steps brighter per channel
# SNES group, sheet, x and y of the sprite in the photo, and how much of it the photo's frame leaves visible
PHOTO_FIGURES = [(149, 0x0000, 160, 104, 16), (150, 0xFC80, 176, 88, 8)]

# Standard NPC palette, SNES index -> GBA index (the same for 137 SNES groups); only for indexes the Japanese sheet doesn't use.
STANDARD_PALETTE = {0: 0, 1: 14, 2: 13, 3: 7, 5: 4, 6: 5, 7: 11, 8: 9, 9: 10, 10: 3, 11: 2, 12: 12, 13: 8, 14: 6, 15: 1}

# GBA sprite id -> frames as (SNES group, sheet pointer, x shift of the SNES sheet inside the GBA frame)
SPRITES = {
    "nurse": (64, [(140, 0x1B00, 0), (140, 0x1C80, 0), (140, 0x1D40, 0), (140, 0x1BC0, 0)]),
    "atm": (291, [(447, 0x2F00, -4), (447, 0x2D00, -4)]),
    "runaway-54": (54, [(149, 0x0000, 0), (184, 0xA960, 0), (184, 0xAA20, 0), (149, 0x0180, 0), (149, 0x0240, 0), (149, 0x00C0, 0)]),
    "runaway-55": (55, [(150, 0xFC80, 0), (434, 0xA4E0, 0), (434, 0xA5A0, 0), (150, 0xFE00, 0), (150, 0xFEC0, 0), (150, 0xFD40, 0)]),
    "runaway-57": (57, [(185, 0x7880, 0), (185, 0x7B80, 0), (185, 0x7A00, 0), (185, 0x7AC0, 0), (185, 0x7940, 0)]),
    "runaway-58": (58, [(187, 0x7400, 0), (187, 0x7100, 0), (187, 0x7280, 0), (187, 0x7340, 0), (187, 0x71C0, 0)]),
    "runaway-186": (186, [(448, 0x41C0, 0)]),
}


def snes_sheet(rom, kind, group, pointer):
    """Pixels of one SNES sprite sheet (4bpp planar tiles, row-major) as a list of rows."""
    entry = (SNES_GROUP_TABLE[kind] + 4 * group)
    header = (int.from_bytes(rom[entry:entry + 3], "little") & 0x3FFFFF)
    height, width, bank = rom[header], rom[header + 1] >> 4, rom[header + 8] - 0xC0
    base = bank << 16 | pointer
    rows = [[0] * (width * 8) for _ in range(height * 8)]
    for t in range(width * height):
        o = base + t * 32
        for y in range(8):
            planes = rom[o + 2 * y], rom[o + 2 * y + 1], rom[o + 16 + 2 * y], rom[o + 17 + 2 * y]
            for x in range(8):
                rows[t // width * 8 + y][t % width * 8 + x] = sum(((p >> (7 - x)) & 1) << i for i, p in enumerate(planes))
    return rows


class GbaSheet:
    """A GBA sprite's graphics: frames side by side, tiles row-major, 4bpp with the left pixel in the low nibble."""

    def __init__(self, rom, sprite):
        entry = GBA_SPRITE_TABLE + 32 * sprite
        self.offset = int.from_bytes(rom[entry + 0x10:entry + 0x13], "little")
        self.frames, self.frame_w, self.frame_h = rom[entry + 0x15], rom[entry + 0x19], rom[entry + 0x1A]
        self.cols, self.rows = self.frames * self.frame_w // 8, self.frame_h // 8
        data = rom[self.offset:self.offset + self.cols * self.rows * 32]
        self.px = [[0] * (self.cols * 8) for _ in range(self.rows * 8)]
        for t in range(self.cols * self.rows):
            for y in range(8):
                for x in range(8):
                    b = data[t * 32 + y * 4 + x // 2]
                    self.px[t // self.cols * 8 + y][t % self.cols * 8 + x] = b >> 4 if x & 1 else b & 15

    def tile_bytes(self, t):
        r, c = divmod(t, self.cols)
        out = bytearray(32)
        for y in range(8):
            row = self.px[r * 8 + y][c * 8:c * 8 + 8]
            for x in range(0, 8, 2):
                out[y * 4 + x // 2] = row[x] | row[x + 1] << 4
        return bytes(out)


def overlay(rom, parts):
    rom = bytearray(rom)
    for offset, path in parts:
        blob = path.read_bytes()
        rom[offset:offset + len(blob)] = blob
    return rom


def port(name, sprite, frames, jp, eb, original, current):
    """Returns (file offset, bytes) covering the GBA tiles that change, and the number of changed pixels."""
    before, now, after = GbaSheet(original, sprite), GbaSheet(current, sprite), GbaSheet(current, sprite)
    sheets = [(snes_sheet(jp, "jp", g, p), snes_sheet(eb, "eb", g, p), dx) for g, p, dx in frames]
    votes = collections.defaultdict(collections.Counter)
    for f, (sj, _, dx) in enumerate(sheets):
        for y, row in enumerate(sj):
            for x, v in enumerate(row):
                if 0 <= x + dx < before.frame_w:
                    votes[v][before.px[y][f * before.frame_w + x + dx]] += 1
    remap = {v: c.most_common(1)[0][0] for v, c in votes.items()}

    def gba_index(v):
        if v not in remap:
            return STANDARD_PALETTE[v]
        assert votes[v][remap[v]] >= 0.9 * sum(votes[v].values()), f"{name}: SNES index {v} does not map cleanly"
        return remap[v]

    changed = set()
    for f, (sj, se, dx) in enumerate(sheets):
        for y, row in enumerate(sj):
            for x, v in enumerate(row):
                gx = f * before.frame_w + x + dx
                if v == se[y][x] or not 0 <= x + dx < before.frame_w or after.px[y][gx] != gba_index(v):
                    continue
                after.px[y][gx] = gba_index(se[y][x])
                changed.add((y // 8) * after.cols + gx // 8)
    first, last = min(changed), max(changed)
    blob = b"".join(after.tile_bytes(t) for t in range(first, last + 1))
    return after.offset + first * 32, blob, sum(a != b for ra, rb in zip(now.px, after.px) for a, b in zip(ra, rb))


def u16(rom, offset):
    return rom[offset] | rom[offset + 1] << 8


def tile_pixels(rom, offset):
    return [rom[offset + i // 2] >> 4 if i & 1 else rom[offset + i // 2] & 15 for i in range(64)]


def pack_pixels(pixels):
    return bytes(pixels[i] | pixels[i + 1] << 4 for i in range(0, 64, 2))


def snes_color(original, role):
    """The SNES color of a standard-palette role: the GBA's NPC palette without its 3-step brightening."""
    gba = u16(original, NPC_PALETTE + 2 * STANDARD_PALETTE[role])
    return sum((30 if gba >> s & 31 == 31 else max((gba >> s & 31) - 3, 0)) << s for s in (0, 5, 10))


def port_photo(jp, eb, original, current):
    """Redraw the photo's Runaway Five figures from EarthBound's sprites, as the SNES engine drew them.

    Roles the photo already shows keep their colors; new roles use snes_color. A cell whose colors no
    longer fit palette bank 4 moves to a fresh bank. Returns the changed tiles, the new palette banks
    and the tilemap edits, each as (file offset, bytes).
    """
    bank4 = [u16(current, PHOTO_PALETTES + (4 * 16 + i) * 2) for i in range(16)]
    cells = {}  # (row, col) -> [tile, 64 colors]
    for group, pointer, ox, oy, width in PHOTO_FIGURES:
        sj, se = snes_sheet(jp, "jp", group, pointer), snes_sheet(eb, "eb", group, pointer)
        covered = [(r, c) for r in range(oy // 8, (oy + 23) // 8 + 1) for c in range(ox // 8, (ox + width - 1) // 8 + 1)]
        for r, c in covered:
            entry = u16(current, PHOTO_TILEMAP + (r * 32 + c) * 2)
            assert entry >> 12 == 4 and not entry & 0xC00, "figure cells use palette bank 4, unflipped"
            tile = entry & 0x3FF
            cells[r, c] = [tile, [bank4[i] for i in tile_pixels(current, PHOTO_TILES + tile * 32)]]
        spots = [(sy, sx, (oy + sy) // 8, (ox + sx) // 8, (oy + sy) % 8 * 8 + (ox + sx) % 8) for sy in range(24) for sx in range(width)]
        roles = collections.defaultdict(collections.Counter)
        for sy, sx, r, c, i in spots:
            if sj[sy][sx]:
                roles[sj[sy][sx]][cells[r, c][1][i]] += 1
        assert all(len(votes) == 1 for votes in roles.values()), f"group {group}: a role has two colors in the photo"
        for sy, sx, r, c, i in spots:
            if se[sy][sx]:
                known = roles.get(se[sy][sx])
                cells[r, c][1][i] = next(iter(known)) if known else snes_color(original, se[sy][sx])
            elif sj[sy][sx]:
                raise ValueError("the EarthBound sprite is smaller; the photo's background would be missing")
    banks = []  # sets of colors, each a fresh 16-color bank (index 0 stays free)
    placed = {}
    for rc, (tile, colors) in sorted(cells.items()):
        if all(c in bank4 for c in colors):
            continue
        bank = next((b for b in banks if len(b | set(colors)) <= 15), None)
        if bank is None:
            banks.append(set())
            bank = banks[-1]
        bank |= set(colors)
        placed[rc] = bank
    tiles, edits = {}, []
    for rc, (tile, colors) in sorted(cells.items()):
        palette = [bank4[0]] + sorted(placed[rc]) if rc in placed else bank4
        pixels = pack_pixels([palette.index(c) for c in colors])
        if pixels != current[PHOTO_TILES + tile * 32:PHOTO_TILES + tile * 32 + 32]:
            tiles[tile] = pixels
        if rc in placed:
            edits.append((PHOTO_TILEMAP + (rc[0] * 32 + rc[1]) * 2, (tile | (5 + banks.index(placed[rc])) << 12).to_bytes(2, "little")))
    first, last = min(tiles), max(tiles)
    blob = b"".join(tiles.get(t) or bytes(current[PHOTO_TILES + t * 32:PHOTO_TILES + t * 32 + 32]) for t in range(first, last + 1))
    palettes = b"".join(c.to_bytes(2, "little") for b in banks for c in ([bank4[0]] + sorted(b) + [0] * (15 - len(b))))
    return (PHOTO_TILES + first * 32, blob), (PHOTO_PALETTES + 5 * 32, palettes), edits


def main():
    jp = Path(sys.argv[1]).read_bytes()
    eb = Path(sys.argv[2] if len(sys.argv) > 2 else REPO / "bin" / "eb.smc").read_bytes()
    original = Path(sys.argv[3] if len(sys.argv) > 3 else REPO / "bin" / "m12fresh.gba").read_bytes()
    current = overlay(original, UPSTREAM)
    for name, (sprite, frames) in SPRITES.items():
        offset, blob, pixels = port(name, sprite, frames, jp, eb, original, current)
        (DATA / f"m2-eb-{name}.bin").write_bytes(blob)
        print(f".org 0x{0x8000000 + offset:07X} :: .incbin \"data/m2-eb-{name}.bin\"  // sprite {sprite}, {pixels} pixels")
    tiles, palettes, edits = port_photo(jp, eb, original, current)
    (DATA / "m2-eb-photo-tiles.bin").write_bytes(tiles[1])
    (DATA / "m2-eb-photo-palettes.bin").write_bytes(palettes[1])
    print(f".org 0x{0x8000000 + tiles[0]:07X} :: .incbin \"data/m2-eb-photo-tiles.bin\"")
    print(f".org 0x{0x8000000 + palettes[0]:07X} :: .incbin \"data/m2-eb-photo-palettes.bin\"")
    runs = []
    for offset, value in edits:
        if runs and runs[-1][0] + 2 * len(runs[-1][1]) == offset:
            runs[-1][1].append(int.from_bytes(value, "little"))
        else:
            runs.append((offset, [int.from_bytes(value, "little")]))
    for offset, values in runs:
        cell = (offset - PHOTO_TILEMAP) // 2
        print(f".org 0x{0x8000000 + PHOTO_TILEMAP:07X} + ({cell // 32} * 32 + {cell % 32}) * 2 :: dh " + ", ".join(f"0x{v:04X}" for v in values))


if __name__ == "__main__":
    main()
