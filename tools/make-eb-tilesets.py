#!/usr/bin/env python3
"""Port EarthBound's map-tileset changes (hospital crosses, DEPT STORE, SHOP, CAFE, ATM, and so on) to the GBA maps.

Usage: make-eb-tilesets.py JP.sfc EB.sfc BASE.gba
  JP.sfc, EB.sfc  the Japanese and the American SNES ROMs (read only, never copied)
  BASE.gba        the game built without this change (it already holds the Twoson theater sign)
Writes src/data/m2-tileset-edits-{both,earthbound}.bin and src/m2-eb-tilesets.asm. The method is in notes/maps/maps.md.
"""
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FREE_ROM = 0xD00000  # unused ROM offset; EarthBound-only data starts after the data both editions share

# Changes that keep a sign consistent with the English script both editions use; everything else is EarthBound only.
BOTH_EDITIONS = {
    (3, 365), (3, 368),                                           # THREEK -> THREED
    *((4, m) for m in range(818, 826)),                           # MONOTOLY -> MONOTOLI
    *((4, m) for m in range(862, 867)),                           # TOPOLLO -> TOPOLLA
    (11, 52), (11, 53), (11, 265), (11, 266), (11, 272), (11, 273),  # TONZURA BROTHERS -> RUNAWAY FIVE
}
# The finder sees several equally good spots for Moonside's HOTEL sign (E, L) and refuses, so (record, x, y) is given.
MANUAL_SPOTS = {(4, 885): [(291, 104, 35)]}
# The GBA drew the department store sign's letters 4 px below the SNES tile grid and on a checker, so they are redrawn,
# not swapped as metatiles. checker_x is a column that shows the checker alone.
SHOP_SIGN = {"record": 252, "x": 98, "y": 38, "checker_x": 103, "drop": 4}
SHOP_SIGN_LETTERS = [(12, 363, 11), (12, 377, 8), (12, 377, 9), (12, 377, 10)]
SHOP_SIGN_COLORS = {15: 1, 12: 10, 11: 9, 9: 12, 10: 13, 8: 14, 2: 2}
SHOP_SIGN_KEYS = {letter[:2] for letter in SHOP_SIGN_LETTERS}
SHOP_SIGN_OUTLINE = 15  # the SNES index of the letters' dark outline
# EarthBound's S shows its fill against the background at two pixels; the other letters have an outline there.
# {letter: [(row, column)]}
SHOP_SIGN_OUTLINE_FIXES = {0: [(2, 0), (3, 6)]}
SNES_TILESETS = {"jp": 0x2F625D, "eb": 0x2F105B}  # table: 20 graphics, 20 arrangements, ...
RECORDS = 0x2D92CC  # GBA map records: graphics, palette, bottom layer, top layer, ..., width, height (0x28 bytes)
RECORD_SIZE = 0x28
GBA_BASE = 0x8000000


def lz77_decompress(data, off):
    size = int.from_bytes(data[off + 1:off + 4], "little")
    out, i = bytearray(), off + 4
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
    return bytes(out), i - off


def lz77_compress(data):
    """Optimal parse; distances start at 2 so the BIOS can also unpack straight into VRAM."""
    n = len(data)
    chains, best_len, best_dist = defaultdict(list), [0] * n, [0] * n
    for i in range(n):
        if i + 3 <= n:
            chain = chains[data[i:i + 3]]
            for j in reversed(chain[-1024:]):
                dist = i - j
                if dist > 4096:
                    break
                if dist < 2:
                    continue
                length = 3
                while length < 18 and i + length < n and data[i + length] == data[j + length]:
                    length += 1
                if length > best_len[i]:
                    best_len[i], best_dist[i] = length, dist
                    if length == 18:
                        break
            chain.append(i)
    cost, step = [0] * (n + 1), [1] * n
    for i in range(n - 1, -1, -1):
        cost[i] = cost[i + 1] + 9
        for length in range(3, best_len[i] + 1):
            if cost[i + length] + 17 < cost[i]:
                cost[i], step[i] = cost[i + length] + 17, length
    out, i = bytearray([0x10]) + n.to_bytes(3, "little"), 0
    while i < n:
        flag_at = len(out)
        out.append(0)
        for bit in range(8):
            if i >= n:
                break
            if step[i] >= 3:
                out[flag_at] |= 0x80 >> bit
                out += bytes([((step[i] - 3) << 4) | ((best_dist[i] - 1) >> 8), (best_dist[i] - 1) & 255])
                i += step[i]
            else:
                out.append(data[i])
                i += 1
    return bytes(out)


def snes_decompress(rom, off):
    """EarthBound's compression; command 2 counts 16-bit units."""
    out = bytearray()
    while rom[off] != 0xFF:
        b, off = rom[off], off + 1
        cmd, length = b >> 5, (b & 31) + 1
        if cmd == 7:
            cmd, length, off = (b & 0x1C) >> 2, (((b & 3) << 8) | rom[off]) + 1, off + 1
        if cmd == 0:
            out += rom[off:off + length]
            off += length
        elif cmd == 1:
            out += bytes([rom[off]]) * length
            off += 1
        elif cmd == 2:
            out += bytes(rom[off:off + 2]) * length
            off += 2
        elif cmd == 3:
            out += bytes((rom[off] + i) & 255 for i in range(length))
            off += 1
        else:
            ref = (rom[off] << 8) | rom[off + 1]
            off += 2
            for i in range(length):
                if cmd == 4:
                    out.append(out[ref + i])
                elif cmd == 5:
                    out.append(int("{:08b}".format(out[ref + i])[::-1], 2))
                else:
                    out.append(out[ref - i])
    return bytes(out)


def snes_tile(gfx, n):
    """8x8 pixels (64 bytes, row-major) of 4bpp planar tile n."""
    o = 32 * n
    return bytes(
        sum(((gfx[o + p // 2 * 16 + (p % 2) + 2 * y] >> (7 - x)) & 1) << p for p in range(4))
        for y in range(8) for x in range(8))


def flipped(px, h, v):
    rows = [px[y * 8:y * 8 + 8] for y in range(8)]
    if v:
        rows.reverse()
    if h:
        rows = [r[::-1] for r in rows]
    return b"".join(rows)


class SnesTilesets:
    """One SNES ROM's map tilesets: render a metatile as 16 tiles of 64 pixels plus their palette numbers."""

    def __init__(self, rom, table):
        self.gfx, self.arr = {}, {}
        for k in range(20):
            for store, index in ((self.gfx, k), (self.arr, 20 + k)):
                ptr = int.from_bytes(rom[table + 4 * index:table + 4 * index + 3], "little") & 0x3FFFFF
                store[k] = snes_decompress(rom, ptr)
        self.tile_cache = {}

    def tile(self, k, n):
        if (k, n) not in self.tile_cache:
            self.tile_cache[k, n] = snes_tile(self.gfx[k], n) if 32 * n + 32 <= len(self.gfx[k]) else bytes(64)
        return self.tile_cache[k, n]

    def metatile_count(self, k):
        return len(self.arr[k]) // 32

    def metatile(self, k, m):
        tiles, pals = [], []
        for i in range(16):
            w = int.from_bytes(self.arr[k][m * 32 + 2 * i:m * 32 + 2 * i + 2], "little")
            tiles.append(flipped(self.tile(k, w & 0x3FF), w >> 14 & 1, w >> 15 & 1))
            pals.append(w >> 10 & 7)
        return tiles, pals


def canon(px):
    """The pixel pattern without the colors: indexes renumbered in order of first use."""
    seen = {}
    return bytes(seen.setdefault(v, len(seen)) for v in px)


UNIFORM = bytes(64)


def changed_metatiles(jp, eb):
    """{(tileset, metatile): (jp tiles, jp palettes, eb tiles, eb palettes)} for every metatile EarthBound redrew."""
    out = {}
    for k in range(20):
        for m in range(min(jp.metatile_count(k), eb.metatile_count(k))):
            a, b = jp.metatile(k, m), eb.metatile(k, m)
            if a != b:
                out[k, m] = a + b
    return out


class Gba:
    def __init__(self, path):
        self.rom = bytearray(Path(path).read_bytes())
        self.records = []
        o = RECORDS
        while True:
            w = struct.unpack_from("<10I", self.rom, o)
            if w[0] >> 24 != 8 or w[1] >> 24 != 8:
                break
            self.records.append((o, w))
            o += RECORD_SIZE
        self.gfx_cache, self.layer_cache = {}, {}

    def u32(self, off):
        return struct.unpack_from("<I", self.rom, off)[0]

    def gfx(self, ptr):
        """Tiles of a tileset: 64 pixels each."""
        if ptr not in self.gfx_cache:
            data, size = lz77_decompress(self.rom, ptr - GBA_BASE)
            tiles = [bytes(v for b in data[t * 32:t * 32 + 32] for v in (b & 15, b >> 4))
                     for t in range(len(data) // 32)]
            self.gfx_cache[ptr] = (tiles, size)
        return self.gfx_cache[ptr][0]

    def palette(self, ptr):
        data, _ = lz77_decompress(self.rom, ptr - GBA_BASE)
        return struct.unpack("<%dH" % (len(data) // 2), data)

    def layer(self, ptr):
        """A map layer: ('flat', entries) for a room, ('blocks', table, [64 entries per 8x8-tile block]) for a town."""
        if ptr >> 24 != 8:
            return None
        if ptr not in self.layer_cache:
            base = ptr - GBA_BASE
            if self.rom[base] == 0x10:
                data, size = lz77_decompress(self.rom, base)
                self.layer_cache[ptr] = ("flat", list(struct.unpack("<%dH" % (len(data) // 2), data)), size)
            else:
                count = self.u32(base)
                offsets = struct.unpack_from("<%dI" % count, self.rom, base + 4)
                blocks, by_offset = [], {}
                for off in offsets[1:]:
                    if off not in by_offset:
                        data, _ = lz77_decompress(self.rom, base + off)
                        by_offset[off] = list(struct.unpack("<64H", data))
                    blocks.append(by_offset[off])
                self.layer_cache[ptr] = ("blocks", offsets, blocks)
        return self.layer_cache[ptr]


def entry_at(layer, width, x, y):
    if layer[0] == "flat":
        return layer[1][y * width + x]
    return layer[2][(y // 8) * ((width + 7) // 8) + x // 8][y % 8 * 8 + x % 8]


class Shapes:
    """Pixel patterns of GBA tiles (ignoring colors), numbered so metatile tiles and map tiles compare as integers."""

    def __init__(self, gba):
        self.gba, self.ids, self.tables = gba, {}, {}
        self.uniform = self.shape(UNIFORM)

    def shape(self, px):
        return self.ids.setdefault(canon(px), len(self.ids))

    def table(self, ptr):
        """[tile][flip bits] -> shape id for a tileset, plus the set of all shapes in it."""
        if ptr not in self.tables:
            per_tile = [[self.shape(flipped(px, v & 1, v >> 1)) for v in range(4)] for px in self.gba.gfx(ptr)]
            self.tables[ptr] = (per_tile, {s for row in per_tile for s in row})
        return self.tables[ptr]

    def grid(self, w):
        """Shape ids of a record's bottom layer: rows[y][x]."""
        per_tile, _ = self.table(w[0])
        layer, width, height = self.gba.layer(w[2]), w[7], w[8]
        by_block = {}

        def ids(entries):
            return [per_tile[e & 0x3FF][e >> 10 & 3] for e in entries]

        if layer[0] == "flat":
            all_ids = ids(layer[1])
            return [all_ids[y * width:(y + 1) * width] for y in range(height)]
        blocks_wide = (width + 7) // 8
        rows = [[0] * width for _ in range(height)]
        for cell, block in enumerate(layer[2]):
            if id(block) not in by_block:
                by_block[id(block)] = ids(block)
            bx, by = cell % blocks_wide * 8, cell // blocks_wide * 8
            for y in range(min(8, height - by)):
                rows[by + y][bx:bx + min(8, width - bx)] = by_block[id(block)][y * 8:y * 8 + min(8, width - bx)]
        return rows


class Placement:
    def __init__(self, key, record, x, y, score):
        self.key, self.record, self.x, self.y, self.score = key, record, x, y, score


class Finder:
    """Finds where the Japanese metatiles sit in the GBA maps, telling look-alike metatiles apart."""

    def __init__(self, gba, shapes, jp, changes):
        self.gba, self.shapes, self.jp, self.changes = gba, shapes, jp, changes
        self.tileset_ids, self.origins, self.known = {}, {}, Counter()
        self.positions, self.merged_cache = {}, {}

    def ids_of(self, k):
        """Shape ids of every Japanese metatile of tileset k."""
        if k not in self.tileset_ids:
            self.tileset_ids[k] = [[self.shapes.shape(t) for t in self.jp.metatile(k, m)[0]]
                                   for m in range(self.jp.metatile_count(k))]
        return self.tileset_ids[k]

    def positional(self, k):
        """({(position, shape): [metatiles]}, [mask of the positions that are blank, per metatile])."""
        if ("pos", k) not in self.tileset_ids:
            index, masks = defaultdict(list), []
            for m, ids in enumerate(self.ids_of(k)):
                masks.append(sum(1 << i for i in range(16) if ids[i] == self.shapes.uniform))
                for i in range(16):
                    if ids[i] != self.shapes.uniform:
                        index[i, ids[i]].append(m)
            self.tileset_ids["pos", k] = (index, masks)
        return self.tileset_ids["pos", k]

    def identify(self, k, cells, minimum=13):
        """The one metatile of tileset k that these 16 map tiles show (at least `minimum` tiles alike), or None."""
        index, masks = self.positional(k)
        blank = sum(1 << i for i in range(16) if cells[i] == self.shapes.uniform)
        hits = Counter(m for i in range(16) if not blank >> i & 1 for m in index.get((i, cells[i]), ()))
        scored = sorted(((n + bin(masks[m] & blank).count("1"), m) for m, n in hits.items()), reverse=True)
        if scored and scored[0][0] >= minimum and (len(scored) == 1 or scored[0][0] > scored[1][0]):
            return scored[0][1]
        return None

    def find(self):
        uniform = self.shapes.uniform
        wanted = {}
        for key in self.changes:
            ids = self.ids_of(key[0])[key[1]]
            wanted[key] = (ids, [i for i in range(16) if ids[i] != uniform])
        candidates = []
        for ri, (_, w) in enumerate(self.gba.records):
            if self.gba.layer(w[2]) is None:
                continue
            available = self.shapes.table(w[0])[1]
            keys = [k for k, (ids, nu) in wanted.items()
                    if nu and sum(ids[i] in available for i in nu) >= -(-6 * len(nu) // 10)]
            if keys:
                candidates += self.search_record(ri, w, keys, wanted)
        self.resolve(candidates)
        for key in [k for k in wanted if k not in {c.key for c in candidates if c.score >= 14}]:
            candidates += self.search_all_merged(key)
        return self.resolve(candidates)

    def search_all_merged(self, key):
        """Placements found with merged colors allowed, in the maps already known to use the tileset."""
        found = []
        for ri, (_, w) in enumerate(self.gba.records):
            if self.known[ri, key[0]]:
                found += self.search_merged(ri, w, key)
        return found if len(found) <= 4 else []

    def search_record(self, ri, w, keys, wanted):
        uniform = self.shapes.uniform
        rows, width, height = self.shapes.grid(w), w[7], w[8]
        where = defaultdict(list)
        for y, row in enumerate(rows):
            for x, s in enumerate(row):
                if s != uniform:
                    where[s].append((x, y))
        found = []
        for key in keys:
            ids, nu = wanted[key]
            anchors = sorted((i for i in nu if ids[i] in where), key=lambda i: len(where[ids[i]]))[:3]
            origins = {(x - i % 4, y - i // 4) for i in anchors for x, y in where[ids[i]][:600]}
            for ox, oy in sorted(origins):
                if ox < 0 or oy < 0 or ox + 4 > width or oy + 4 > height:
                    continue
                cells = [rows[oy + i // 4][ox + i % 4] for i in range(16)]
                hit = sum(cells[i] == ids[i] for i in nu)
                score = sum(cells[i] == ids[i] for i in range(16))
                if hit >= -(-6 * len(nu) // 10) and score >= 10 and not self.better_metatile(key, cells, score):
                    found.append(Placement(key, ri, ox, oy, score))
        return found

    def better_metatile(self, key, cells, score):
        """True if another metatile of the tileset explains these 16 tiles at least as well."""
        mine = self.ids_of(key[0])[key[1]]
        for ids in self.ids_of(key[0]):
            if ids != mine and sum(a == b for a, b in zip(cells, ids)) >= score:
                return True
        return False

    def merged_like(self, snes_px, gba_px):
        """True if the GBA tile is the SNES tile with some colors merged (the GBA merged colors that look the same)."""
        seen = {}
        return (all(seen.setdefault(s, g) == g and (s == 0) == (g == 0) for s, g in zip(snes_px, gba_px))
                and len(set(gba_px)) >= min(2, len(set(snes_px))))

    def tile_positions(self, ri, w):
        if ri not in self.positions:
            layer, by_tile = self.gba.layer(w[2]), defaultdict(list)
            for y in range(w[8]):
                for x in range(w[7]):
                    by_tile[entry_at(layer, w[7], x, y) & 0x3FF].append((x, y))
            self.positions[ri] = by_tile
        return self.positions[ri]

    def merged_tiles(self, ptr, snes_px):
        """Tiles of a tileset that are this SNES tile, flipped or not, with colors merged."""
        if (ptr, snes_px) not in self.merged_cache:
            self.merged_cache[ptr, snes_px] = {
                t for t, px in enumerate(self.gba.gfx(ptr))
                if any(self.merged_like(snes_px, flipped(px, v & 1, v >> 1)) for v in range(4))}
        return self.merged_cache[ptr, snes_px]

    def search_merged(self, ri, w, key):
        """Placements of a metatile whose tiles lost their exact shape to merged colors."""
        jp_tiles = self.changes[key][0]
        tiles, layer, by_tile = self.gba.gfx(w[0]), self.gba.layer(w[2]), self.tile_positions(ri, w)
        informative = [i for i in range(16) if len(set(jp_tiles[i])) > 1]
        anchors = sorted(informative, key=lambda i: -len(set(jp_tiles[i])))[:2]
        origin = self.origins.get(ri)
        found = {}
        for i in anchors:
            for t in self.merged_tiles(w[0], jp_tiles[i]):
                for x, y in by_tile.get(t, ()):
                    ox, oy = x - i % 4, y - i // 4
                    if origin and (ox % 4, oy % 4) != origin or ox < 0 or oy < 0 or ox + 4 > w[7] or oy + 4 > w[8]:
                        continue
                    score = 0
                    for j in range(16):
                        e = entry_at(layer, w[7], ox + j % 4, oy + j // 4)
                        score += self.merged_like(jp_tiles[j], flipped(tiles[e & 0x3FF], e >> 10 & 1, e >> 11 & 1))
                    if score >= 14:
                        found[ox, oy] = Placement(key, ri, ox, oy, score)
        return list(found.values())

    def resolve(self, candidates):
        """Keep the best-scoring placement per spot, on the map's own 4-tile grid, with enough evidence."""
        grid = defaultdict(Counter)
        for p in candidates:
            if p.score >= 14:
                grid[p.record][p.x % 4, p.y % 4] += 2 if p.score == 16 else 1
        self.origins = {ri: votes.most_common(1)[0][0] for ri, votes in grid.items()}
        evidence = Counter((p.record, p.key[0]) for p in candidates if p.score == 16)
        self.known = Counter((p.record, p.key[0]) for p in candidates if p.score >= 14)
        best = {}
        for p in sorted(candidates, key=lambda p: -p.score):
            if (p.x % 4, p.y % 4) != self.origins.get(p.record, (p.x % 4, p.y % 4)):
                continue
            if p.score < 14 and not (p.score >= 12 and evidence[p.record, p.key[0]]):
                continue
            best.setdefault((p.record, p.x, p.y), p)
        found = defaultdict(list)
        for p in best.values():
            found[p.key].append(p)
        return found


class TilesetEdit:
    """A GBA tileset that gets new tiles in slots no map uses."""

    def __init__(self, gba, ptr):
        self.ptr, self.tiles = ptr, list(gba.gfx(ptr))
        referenced = {0}  # the engine fills a room's missing layer with tile 0, so it must stay blank
        for _, w in gba.records:
            if w[0] == ptr:
                for table in (w[2], w[3]):
                    layer = gba.layer(table)
                    if layer:
                        entries = layer[1] if layer[0] == "flat" else [e for block in layer[2] for e in block]
                        referenced |= {e & 0x3FF for e in entries}
        unused = [t for t in range(len(self.tiles)) if t not in referenced]
        self.free = [t for t in unused if self.tiles[t] == UNIFORM]
        self.spare = [t for t in unused if self.tiles[t] != UNIFORM]
        self.borrowed = []
        self.lookup = {}
        for t, px in enumerate(self.tiles):
            if px != UNIFORM:
                for v in range(4):
                    self.lookup.setdefault(flipped(px, v & 1, v >> 1), (t, v))
        self.changed = False

    def entry_bits(self, target):
        """(tile, flip bits) drawing the target pixels; a new tile when no existing one does."""
        if target not in self.lookup:
            if not self.free:
                if not self.spare:
                    raise SystemExit("tileset %08X has no free tile left" % self.ptr)
                self.borrowed.append(self.spare.pop(0))
                self.free.append(self.borrowed[-1])
            t = self.free.pop(0)
            self.tiles[t], self.changed = target, True
            for v in range(4):
                self.lookup.setdefault(flipped(target, v & 1, v >> 1), (t, v))
        return self.lookup[target]

    def packed(self):
        return b"".join(bytes(px[i] | px[i + 1] << 4 for i in range(0, 64, 2)) for px in self.tiles)


class Planner:
    """Turns the placements into new tiles and new map entries."""

    def __init__(self, gba, shapes, jp, changes, finder):
        self.gba, self.shapes, self.jp, self.changes, self.finder = gba, shapes, jp, changes, finder
        self.found = finder.find()
        for key, spots in MANUAL_SPOTS.items():
            if key in finder.changes:
                self.found[key] += [Placement(key, record, x, y, 16) for record, x, y in spots]
        self.tilesets = {}
        self.edits = defaultdict(dict)   # layer pointer -> {(x, y): (old entry, new entry)}
        self.hand_drawn = set()
        self.report = []
        self.quality = Counter()  # new tiles by where their color indexes came from, see draw()

    def tileset(self, ptr):
        if ptr not in self.tilesets:
            self.tilesets[ptr] = TilesetEdit(self.gba, ptr)
        return self.tilesets[ptr]

    def plan(self):
        by_record = defaultdict(list)
        for key, placements in sorted(self.found.items()):
            for p in placements:
                by_record[p.record].append(p)
        for ri, placements in sorted(by_record.items()):
            _, w = self.gba.records[ri]
            pal, layer = self.gba.palette(w[1]), self.gba.layer(w[2])
            cal = self.calibrate(ri, w, {p.key[0] for p in placements})
            for p in placements:
                self.convert(p, w, pal, layer, cal)
        if SHOP_SIGN_KEYS <= set(self.finder.changes):
            self.plan_shop_sign()

    def vote(self, cal, jp_tiles, jp_pals, w, layer, x, y, cells):
        """Learn which GBA color index each SNES one became, per (SNES palette, GBA palette row) pair.

        The GBA merged SNES colors that look alike, so a tile counts when its pixels map one way, SNES to GBA.
        """
        tiles = self.gba.gfx(w[0])
        for i in cells:
            e = entry_at(layer, w[7], x + i % 4, y + i // 4)
            px = flipped(tiles[e & 0x3FF], e >> 10 & 1, e >> 11 & 1)
            seen = {}
            if all(seen.setdefault(snes, gba_idx) == gba_idx and (snes == 0) == (gba_idx == 0)
                   for snes, gba_idx in zip(jp_tiles[i], px)):
                for snes, gba_idx in seen.items():
                    if snes:
                        cal[jp_pals[i], e >> 12][snes][gba_idx] += 1

    def calibrate(self, ri, w, tilesets):
        """Color index translation for a map, learned from every metatile of the tilesets that can be told apart."""
        cal = defaultdict(lambda: defaultdict(Counter))
        layer, origin = self.gba.layer(w[2]), self.finder.origins.get(ri)
        if origin:
            rows = self.shapes.grid(w)
            for k in tilesets:
                for y in range(origin[1], w[8] - 3, 4):
                    for x in range(origin[0], w[7] - 3, 4):
                        m = self.finder.identify(k, [rows[y + i // 4][x + i % 4] for i in range(16)])
                        if m is not None:
                            tiles, pals = self.jp.metatile(k, m)
                            self.vote(cal, tiles, pals, w, layer, x, y, range(16))
        return cal

    def convert(self, p, w, pal, layer, cal):
        jp_tiles, jp_pals, eb_tiles, eb_pals = self.changes[p.key]
        tileset = self.tileset(w[0])
        here = defaultdict(lambda: defaultdict(Counter))
        self.vote(here, jp_tiles, jp_pals, w, layer, p.x, p.y, range(16))
        for key, table in here.items():
            for snes, counts in table.items():
                cal[key][snes].update(counts)
        entries = [entry_at(layer, w[7], p.x + i % 4, p.y + i // 4) for i in range(16)]
        shown = [self.shapes.shape(flipped(tileset.tiles[e & 0x3FF], e >> 10 & 1, e >> 11 & 1)) for e in entries]
        like_eb = sum(s == self.shapes.shape(t) for s, t in zip(shown, eb_tiles))
        like_jp = sum(s == self.shapes.shape(t) for s, t in zip(shown, jp_tiles))
        if like_eb > like_jp:
            self.report.append((p, "already EarthBound"))
            return
        beside = Counter((jp_pals[i], e >> 12) for i, e in enumerate(entries))
        for i, old in enumerate(entries):
            if jp_tiles[i] == eb_tiles[i] and jp_pals[i] == eb_pals[i]:
                continue
            own = self.own_pairs(jp_tiles[i], old, tileset.tiles) if jp_pals[i] == eb_pals[i] else {}
            new = self.draw(eb_tiles[i], eb_pals[i], old, tileset, pal, here, cal, beside, own)
            if new is None:
                self.report.append((p, "tile %d: no GBA colors for the new pixels" % i))
                continue
            self.edit_cell(w, p.x + i % 4, p.y + i // 4, old, new)

    def edit_cell(self, w, x, y, old, new):
        """Replace a map entry in the bottom layer, and in the top layer where that repeats it."""
        self.edits[w[2]][x, y] = (old, new)
        top = self.gba.layer(w[3])
        if top and entry_at(top, w[7], x, y) == old:
            self.edits[w[3]][x, y] = (old, new)

    def plan_shop_sign(self):
        """DRUG -> SHOP on the Fourside department store sign, drawn in the layout the GBA gave its letters."""
        sign = SHOP_SIGN
        self.hand_drawn |= SHOP_SIGN_KEYS
        _, w = self.gba.records[sign["record"]]
        layer, tileset = self.gba.layer(w[2]), self.tileset(w[0])

        def column(x):
            """The 8 x 16 pixels of two stacked map tiles, row by row."""
            entries = [entry_at(layer, w[7], x, sign["y"] + j) for j in (0, 1)]
            return entries, b"".join(flipped(tileset.tiles[e & 0x3FF], e >> 10 & 1, e >> 11 & 1) for e in entries)

        start, stop = sign["drop"] * 8, (sign["drop"] + 8) * 8
        checker = column(sign["checker_x"])[1][start:stop]

        def lettering(snes_px):
            return bytes(checker[i] if v == 1 else SHOP_SIGN_COLORS[v] for i, v in enumerate(snes_px))

        for n, (k, m, i) in enumerate(SHOP_SIGN_LETTERS):
            entries, pixels = column(sign["x"] + n)
            jp_tiles, _, eb_tiles, _ = self.changes[k, m]
            if lettering(jp_tiles[i]) != pixels[start:stop]:
                raise SystemExit("shop sign letter %d is not the Japanese letter in the GBA's layout" % n)
            eb_tile = bytearray(eb_tiles[i])
            for row, col in SHOP_SIGN_OUTLINE_FIXES.get(n, ()):
                eb_tile[row * 8 + col] = SHOP_SIGN_OUTLINE
            drawn = pixels[:start] + lettering(eb_tile) + pixels[stop:]
            for j, entry in enumerate(entries):
                tile, flips = tileset.entry_bits(drawn[j * 64:j * 64 + 64])
                new = tile | (flips & 1) << 10 | (flips >> 1) << 11 | entry >> 12 << 12
                self.edit_cell(w, sign["x"] + n, sign["y"] + j, entry, new)

    @staticmethod
    def own_pairs(jp_tile, entry, tiles):
        """{SNES index: GBA index} of the tile the map shows now, if it is the Japanese tile (colors merged at most)."""
        px = flipped(tiles[entry & 0x3FF], entry >> 10 & 1, entry >> 11 & 1)
        seen = {}
        if all(seen.setdefault(s, g) == g and (s == 0) == (g == 0) for s, g in zip(jp_tile, px)):
            return {s: g for s, g in seen.items() if s}
        return {}

    def draw(self, snes_px, snes_pal, old, tileset, pal, here, cal, beside, own):
        """The map entry showing these SNES pixels in GBA colors, or None.

        Night palettes differ per row, so it reuses (SNES, GBA) index pairs the map already has;
        `quality` counts where they came from: -1 the old tile, 0 neighbors, 1 the map, 3 inferred, 4 same day color.
        """
        wanted = set(snes_px) - {0}
        if wanted <= set(own):
            self.quality[-1] += 1
            tile, flips = tileset.entry_bits(bytes(own[i] if i else 0 for i in snes_px))
            return tile | (flips & 1) << 10 | (flips >> 1) << 11 | old >> 12 << 12
        colors = defaultdict(Counter)
        for table in (here, cal):
            for (p, q), pairs in table.items():
                for snes, counts in pairs.items():
                    if p == snes_pal:
                        for gba_idx, n in counts.items():
                            colors[snes][pal[q * 16 + gba_idx]] += n * (1000 if table is here else 1)

        def usage(q):
            return -sum(len(c) for c in cal[snes_pal, q].values()) if (snes_pal, q) in cal else 0

        rows = sorted(range(16), key=lambda q: (-beside[snes_pal, q], q != old >> 12, usage(q)))
        for strict in (True, False):
            options = []
            for position, q in enumerate(rows):
                index, level = {}, {}
                for rank, table in enumerate((here, cal)):
                    for snes, counts in table.get((snes_pal, q), {}).items():
                        if snes not in index and (len(counts) == 1 or not strict or table is here):
                            index[snes] = counts.most_common(1)[0][0]
                            level[snes] = rank + (0 if len(counts) == 1 or table is here else 2)
                missing, unused = set(range(1, 16)) - set(index), set(range(1, 16)) - set(index.values())
                if len(missing) == len(unused) == 1:
                    snes = missing.pop()
                    index[snes], level[snes] = unused.pop(), 3
                for snes in wanted - set(index):
                    if colors[snes]:
                        day = colors[snes].most_common(1)[0][0]
                        like = [j for j in range(1, 16) if j not in index.values() and pal[q * 16 + j] == day]
                        if len(like) == 1:
                            index[snes], level[snes] = like[0], 4
                if wanted <= set(index):
                    local = sum(i in here.get((snes_pal, q), ()) for i in wanted)
                    options.append((-local, max((level[i] for i in wanted), default=0), position, q, index))
            if options:
                _, level, _, q, index = min(options, key=lambda o: o[:3])
                self.quality[level] += 1
                tile, flips = tileset.entry_bits(bytes(index[i] if i else 0 for i in snes_px))
                return tile | (flips & 1) << 10 | (flips >> 1) << 11 | q << 12
        return None


def align4(n):
    return -(-n // 4) * 4


class Writer:
    """Collects the ROM writes for one edition: in-place edits plus new data at `start` and up."""

    def __init__(self, gba, planner, start):
        self.gba, self.planner, self.start = gba, planner, start
        self.writes = []        # (name, ROM offset, bytes)
        self.blob = bytearray()  # new data, placed from `start`
        self.blob_index = {}

    def place(self, data):
        """Address (ROM offset) of data in the new area; identical data is stored once."""
        if data not in self.blob_index:
            self.blob_index[data] = self.start + len(self.blob)
            self.blob += data + bytes(align4(len(data)) - len(data))
        return self.blob_index[data]

    def repoint(self, name, old_ptr, new_offset, fields):
        """Rewrite every record field that held old_ptr (and report any other pointer to it)."""
        found = [o + 4 * f for o, w in self.gba.records for f in fields if w[f] == old_ptr]
        word, elsewhere, o = struct.pack("<I", old_ptr), [], self.gba.rom.find(struct.pack("<I", old_ptr))
        while o >= 0:
            if o % 4 == 0 and o not in found:
                elsewhere.append(o)
            o = self.gba.rom.find(word, o + 1)
        if elsewhere:
            raise SystemExit("%s: other pointers to %08X at %s" % (name, old_ptr, [hex(o) for o in elsewhere]))
        for o in found:
            self.writes.append(("%s pointer" % name, o, struct.pack("<I", new_offset + GBA_BASE)))

    def tilesets(self):
        for ptr, ts in self.planner.tilesets.items():
            if not ts.changed:
                continue
            data = lz77_compress(ts.packed())
            name = "tileset %08X" % ptr
            if len(data) <= self.gba.gfx_cache[ptr][1]:
                self.writes.append((name, ptr - GBA_BASE, data))
            else:
                new = self.place(data)
                self.repoint(name, ptr, new, (0,))

    def layers(self):
        for ptr, edits in self.planner.edits.items():
            layer = self.gba.layer(ptr)
            width = next(w[7] for _, w in self.gba.records if ptr in (w[2], w[3]))
            name = "map layer %08X" % ptr
            if layer[0] == "flat":
                entries = list(layer[1])
                for (x, y), (old, new) in edits.items():
                    assert entries[y * width + x] == old
                    entries[y * width + x] = new
                data = lz77_compress(struct.pack("<%dH" % len(entries), *entries))
                if len(data) <= layer[2]:
                    self.writes.append((name, ptr - GBA_BASE, data))
                else:
                    self.repoint(name, ptr, self.place(data), (2, 3))
                continue
            offsets, blocks_wide = list(layer[1]), (width + 7) // 8
            cells = defaultdict(dict)
            for (x, y), (old, new) in edits.items():
                cells[(y // 8) * blocks_wide + x // 8][y % 8 * 8 + x % 8] = (old, new)
            for cell, changes in cells.items():
                entries = list(layer[2][cell])
                for i, (old, new) in changes.items():
                    assert entries[i] == old
                    entries[i] = new
                new_block = self.place(lz77_compress(struct.pack("<64H", *entries)))
                offsets[cell + 1] = (new_block - (ptr - GBA_BASE)) & 0xFFFFFFFF
            table = struct.pack("<I%dI" % len(offsets), len(offsets), *offsets)
            self.writes.append((name + " offsets", ptr - GBA_BASE, table))

    def run(self):
        self.tilesets()
        self.layers()
        if self.blob:
            self.writes.append(("new tiles and map blocks", self.start, bytes(self.blob)))
        return self.writes


def patched(rom, writes):
    out = bytearray(rom)
    for _, offset, data in writes:
        out[offset:offset + len(data)] = data
    return out


def make_variant(gba, shapes, jp, changes, keys, start):
    finder = Finder(gba, shapes, jp, {k: v for k, v in changes.items() if k in keys})
    planner = Planner(gba, shapes, jp, changes, finder)
    planner.plan()
    return planner, Writer(gba, planner, start).run()


def verify(gba, planner, writes):
    """Read the patched ROM back: every edited cell must hold its new entry and every other cell its old one."""
    after = Gba.__new__(Gba)
    after.rom, after.gfx_cache, after.layer_cache = patched(gba.rom, writes), {}, {}
    after.records = [(o, struct.unpack_from("<10I", after.rom, o)) for o, _ in gba.records]
    wrong = 0
    for (_, w), (_, w2) in zip(gba.records, after.records):
        for field in (2, 3):
            before_layer, after_layer = gba.layer(w[field]), after.layer(w2[field])
            if before_layer is None:
                continue
            edits = planner.edits.get(w[field], {})
            for y in range(w[8]):
                for x in range(w[7]):
                    expected = edits[x, y][1] if (x, y) in edits else entry_at(before_layer, w[7], x, y)
                    wrong += entry_at(after_layer, w2[7], x, y) != expected
    return wrong


def asm_line(name, offset, data, blob_name, blob_offset):
    if len(data) == 4:
        return ".org 0x%X :: dw 0x%X //%s" % (offset + GBA_BASE, struct.unpack("<I", data)[0], name)
    return '.org 0x%X :: .incbin "data/%s", 0x%X, 0x%X //%s' % (
        offset + GBA_BASE, blob_name, blob_offset, len(data), name)


def write_outputs(both, earthbound):
    only = [w for w in earthbound if w not in both]
    lines = [
        "// Generated by tools/make-eb-tilesets.py; change the tool, not this file.",
        "// Town and room maps redrawn like EarthBound's: hospital crosses, DEPT STORE, SHOP, CAFE, ATM, and so on.",
        "",
        "// The MOTHER edition's original art already has MOTHER 2's names, so it takes none of this.",
        ".ifndef m12_edition_mother",
        "",
        "// Names the English script shares (Threed, Monotoli, Topolla, the Runaway Five banner)",
    ]
    for writes, blob_name, header in ((sorted(both, key=lambda w: w[1]), "m2-tileset-edits-both.bin", None),
                                      (sorted(only, key=lambda w: w[1]), "m2-tileset-edits-earthbound.bin",
                                       "\n// EarthBound only")):
        if header:
            lines.append(header)
        blob = bytearray()
        for name, offset, data in writes:
            lines.append(asm_line(name, offset, data, blob_name, len(blob)))
            if len(data) != 4:
                blob += data
        (REPO / "src" / "data" / blob_name).write_bytes(blob)
    lines.append(".endif")
    (REPO / "src" / "m2-eb-tilesets.asm").write_text("\n".join(lines) + "\n")


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    jp_rom, eb_rom, base = (Path(a).read_bytes() if i < 2 else a for i, a in enumerate(sys.argv[1:]))
    jp, eb = SnesTilesets(jp_rom, SNES_TILESETS["jp"]), SnesTilesets(eb_rom, SNES_TILESETS["eb"])
    changes = changed_metatiles(jp, eb)
    gba = Gba(base)
    shapes = Shapes(gba)
    results = {}
    start = FREE_ROM
    for edition, keys in (("both", BOTH_EDITIONS & set(changes)), ("earthbound", set(changes))):
        planner, writes = make_variant(gba, shapes, jp, changes, keys, start)
        if not writes:
            raise SystemExit("%s: nothing to change. BASE.gba must be a build made without this change (main with the "
                             "m2-eb-tilesets.asm include commented out), not one that already has it." % edition)
        wrong = verify(gba, planner, writes)
        placed = sum(len(v) for v in planner.found.values())
        new_tiles = sum(sum(a != b for a, b in zip(gba.gfx(p), t.tiles)) for p, t in planner.tilesets.items())
        borrowed = sum(len(t.borrowed) for t in planner.tilesets.values())
        print("%s: %d metatile spots, %d new tiles (%d in slots no map uses but not empty), %d cells differ from plan"
              % (edition, placed, new_tiles, borrowed, wrong))
        print("  tiles drawn by index source (see Planner.draw): %s" % dict(sorted(planner.quality.items())))
        for ptr, t in planner.tilesets.items():
            if t.borrowed:
                print("  tileset %08X borrowed unused non-empty tiles %s" % (ptr, t.borrowed))
        for placement, text in planner.report:
            print("  %s at record %d (%d, %d): %s" % (placement.key, placement.record, placement.x, placement.y, text))
        if wrong:
            raise SystemExit("patched maps do not read back as planned")
        results[edition] = writes
        start = (max(o + len(d) for _, o, d in writes) + 0xFF) // 0x100 * 0x100
    unplaced = sorted(set(changes) - set(planner.found) - planner.hand_drawn)
    print("metatiles with no spot in the GBA maps (unused, already done, or not found): %s" % unplaced)
    write_outputs(results["both"], results["earthbound"])


if __name__ == "__main__":
    main()
