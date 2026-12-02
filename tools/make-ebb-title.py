#!/usr/bin/env python3
"""Build src/data/m1-ebb-title-*.bin: the EarthBound Beginnings title with the big BEGINNINGS, drawn by MOTHER 1's own title routine.

Usage: make-ebb-title.py EBB_NES_ROM NEWTITLE_BIGSUBTITLE_IPS [GBA_ROM]
EBB_NES_ROM is the Wii U Virtual Console release (SHA-1 f338af0a...). The IPS is 989fox989's NewTitle_BigSubtitle.ips from the
Earthbound Beginnings Consistent Version v2.0 (romhacking.net hack 5669), which the Definitive Edition uses as its default title.
GBA_ROM defaults to bin/m12fresh.gba (the unpatched game).

MOTHER 1's title code is the Famicom game's: NES 2bpp tiles unpacked to BG tile ids, NES color numbers, and nametable bytes.
The new title is the same kind of data, so its tiles come straight from the patched cartridge's CHR ROM, under the MMC3 bank
settings the title and the two credit cards run with. Those banks and the nametable rows below were read once from an emulator's PPU.
The credit cards stay as the cartridge has them, and the GBA keeps its own second copyright line, "Program: (C) 2003 Nintendo".

Writes: gfx-a (128 tiles for BG ids 0-0x7F), gfx-b (128 tiles for ids 0x80-0xFF), map (15 rows of 32 entries from map row 4),
card-2 (the second credit card's 6 rows of one byte each from map row 7), and map.asm, which tells src/m1-ebb-title.asm
where the map goes and how long it is.
"""
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "src" / "data"

EBB_SHA1 = "f338af0af0058dc692d6003e04b4094bb324d2c5"
TITLED_SHA1 = "98e5775574e5895c44bd5afe5cad4ce0f62b9747"   # EBB with NewTitle_BigSubtitle.ips
NES_HEADER, PRG_BANK, CHR_KB, TILE = 16, 0x4000, 0x400, 16
# MMC3 1 KB CHR banks behind each 64-tile slice of the BG pattern table: first tile id of the slice -> bank
TITLE_BANKS = {0x00: 0x7C, 0x40: 0x41, 0x80: 0xD8, 0xC0: 0xD9}
CARD_BANKS = {0x80: 0x40, 0xC0: 0x41}

# MOTHER 1's title routine unpacks two blobs to BG tile ids 0-0x7F and 0x80-0xFF
BLOB_TILES, BLOB_B_BASE = 0x80, 0x80
MAP_FIRST_ROW, MAP_ROWS, MAP_COLUMNS = 4, 15, 32      # the title's map entries cover these rows of BG0's map
BG0_MAP_VRAM, DMA_ENABLE, PALETTE_1 = 0x6000000, 0x80000000, 0x1000
BLOB_A_ORIGIN = 0xF6371C                      # the GBA's own copyright tiles (ROM offset); ids 0x18-0x2F hold the program line
PROGRAM_TILES = range(0x18, 0x30)
TABLE_ORIGIN = 0xF2A0F0                       # the game's title map, one byte per entry, 32 per row from map row 6
PROGRAM_TABLE_ROWS = (10, 11)                 # its rows with "Program: (C) 2003 Nintendo" and the descender of the g
CARD_BUFFER_ROWS = 6                          # the credit cards are 6 rows of 32 at map row 7

# The cartridge's title nametable, rows 9-19 (the logo) and 24 (the copyright line), 32 columns each
NAMETABLE = {
    9: "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 40  41 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00",
    10: "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 8A  42 50 00 00 00 00 00 00 00 00 00 00 00 BA BB 00",
    11: "00 00 BF 80 81 82 83 84 85 86 87 88 89 BF 8A 8A  8B 8C E9 EA EB 8D 8E 8A C0 C1 C2 C3 C4 00 00 00",
    12: "00 00 9E 90 91 92 93 94 95 96 97 98 99 9A 8A 8A  9B 9C F9 FA FB 9D 8E 8A D0 D1 C2 D3 8A 00 00 00",
    13: "00 00 9F A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA 8A 8A  AB AC EC ED EE AD 8E 8A 8A E1 C2 D3 8A 00 00 00",
    14: "00 00 BF B0 B1 B2 B3 B4 B5 B6 B7 BF B9 BF 8A 8A  BF BC FC FD FE BD BE 8A 8A F1 C2 F3 F4 00 00 00",
    15: "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 F0  51 52 00 00 00 00 00 00 00 00 00 00 00 00 00 00",
    16: "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 60  61 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00",
    17: "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00  00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00",
    18: "00 00 00 00 00 00 00 00 00 C5 C6 C7 C8 C9 CA CB  CC CD CE CF E5 E6 E7 E8 00 00 00 00 00 00 00 00",
    19: "00 00 00 00 00 00 00 00 00 D5 D6 D7 D8 D9 DA DB  DC DD DE DF F5 F6 F7 F8 00 00 00 00 00 00 00 00",
    24: "00 00 00 00 00 00 00 43 44 45 46 47 70 69 6A 6B  6C 6D 6E 6F 53 54 55 56 57 00 00 00 00 00 00 00",
}
# Where the GBA draws them: the NES crops its left 8 pixels, so everything moves one column left, and the logo's 11 rows
# start at the map's first row. The copyright line leaves a row of black under the logo, and the program line comes below it.
COLUMN_SHIFT = -1
LOGO_NT_ROWS, LOGO_MAP_ROW = range(9, 20), MAP_FIRST_ROW
COPYRIGHT_NT_ROW, COPYRIGHT_MAP_ROW = 24, 16
PROGRAM_MAP_ROW = 17
# The cartridge draws a still Earth in the background under the sprites. The GBA turns the sprites on a few frames into the
# fade-in, so these 12 entries use BG palette 1 (the Earth's own blue and white) and no orange globe shows first.
BACKGROUND_EARTH_NT_ROWS, BACKGROUND_EARTH_NT_COLUMNS = range(11, 15), range(18, 21)

# The second credit card: EBB puts "presented by" above the line and the name below (the GBA had the name above and "presents" below).
# Entries are (buffer row, column, tile ids). The first card is the same in both games and stays as the game draws it.
CARD_2 = [
    (0, 13, [0xD9, 0xDA, 0xDB, 0xDC, 0xDD, 0xDE, 0xCE, 0xCF]), (1, 13, [0xD8]), (1, 20, [0xDF]),
    (2, 0, [0xCC] * 21), (4, 8, list(range(0xF3, 0x100))),
]
CARD_1_TILES = [0xC8, 0xC9, 0xCA, 0xCB, 0xCC, 0xCD, 0xCE, 0xCF, 0xD8, 0xDF, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8]


def apply_ips(rom, patch):
    out = bytearray(rom)
    position = 5
    while patch[position:position + 3] != b"EOF":
        offset = int.from_bytes(patch[position:position + 3], "big")
        size = int.from_bytes(patch[position + 3:position + 5], "big")
        position += 5
        if size:
            out[offset:offset + size] = patch[position:position + size]
            position += size
        else:
            run = int.from_bytes(patch[position:position + 2], "big")
            out[offset:offset + run] = bytes([patch[position + 2]]) * run
            position += 3
    return bytes(out)


def chr_tile(rom, banks, tile_id):
    first = max(slice_start for slice_start in banks if slice_start <= tile_id)
    chr_start = NES_HEADER + rom[4] * PRG_BANK
    start = chr_start + banks[first] * CHR_KB + (tile_id - first) * TILE
    return rom[start:start + TILE]


def nametable_row(nt_row):
    return bytes.fromhex(NAMETABLE[nt_row])


def build(base, titled, gba):
    blobs = {"a": bytearray(BLOB_TILES * TILE), "b": bytearray(BLOB_TILES * TILE)}

    # Blob B: the credit card tiles keep their ids (the game's code and the second card name them), read from the plain
    # cartridge; the patch must leave them alone. The logo takes the free ids, then blob A's.
    card_ids = sorted(set(CARD_1_TILES) | {t for _, _, ids in CARD_2 for t in ids})
    for tile_id in card_ids:
        tile = chr_tile(base, CARD_BANKS, tile_id)
        assert tile == chr_tile(titled, CARD_BANKS, tile_id), f"the patch changes credit card tile {tile_id:#x}"
        start = (tile_id - BLOB_B_BASE) * TILE
        blobs["b"][start:start + TILE] = tile
    for tile_id in PROGRAM_TILES:
        start = BLOB_A_ORIGIN + tile_id * TILE
        blobs["a"][tile_id * TILE:(tile_id + 1) * TILE] = gba[start:start + TILE]
    free_ids = iter([i for i in range(BLOB_B_BASE, BLOB_B_BASE + BLOB_TILES) if i not in card_ids] +
                    [i for i in range(1, BLOB_TILES) if i not in PROGRAM_TILES])
    assigned = {bytes(TILE): 0}

    def allocate(tile):
        if tile not in assigned:
            tile_id = next(free_ids)
            blob, base_id = ("b", BLOB_B_BASE) if tile_id >= BLOB_B_BASE else ("a", 0)
            blobs[blob][(tile_id - base_id) * TILE:(tile_id - base_id + 1) * TILE] = tile
            assigned[tile] = tile_id
        return assigned[tile]

    entries = [0] * (MAP_ROWS * MAP_COLUMNS)

    def draw_row(nt_row, map_row):
        for column, tile_id in enumerate(nametable_row(nt_row)):
            if tile_id:
                entry = allocate(chr_tile(titled, TITLE_BANKS, tile_id))
                if nt_row in BACKGROUND_EARTH_NT_ROWS and column in BACKGROUND_EARTH_NT_COLUMNS:
                    entry |= PALETTE_1
                entries[(map_row - MAP_FIRST_ROW) * MAP_COLUMNS + column + COLUMN_SHIFT] = entry

    for nt_row in LOGO_NT_ROWS:
        draw_row(nt_row, LOGO_MAP_ROW + nt_row - LOGO_NT_ROWS.start)
    draw_row(COPYRIGHT_NT_ROW, COPYRIGHT_MAP_ROW)
    for i, table_row in enumerate(PROGRAM_TABLE_ROWS):
        start = TABLE_ORIGIN + table_row * 32
        for column, tile_id in enumerate(gba[start:start + 32]):
            entries[(PROGRAM_MAP_ROW + i - MAP_FIRST_ROW) * MAP_COLUMNS + column] = tile_id
    map_bytes = b"".join(entry.to_bytes(2, "little") for entry in entries)

    card_2 = bytearray(CARD_BUFFER_ROWS * 32)
    for row, column, tile_ids in CARD_2:
        for i, tile_id in enumerate(tile_ids):
            card_2[row * 32 + column + i] = tile_id
    return bytes(blobs["a"]), bytes(blobs["b"]), map_bytes, bytes(card_2)


def map_asm():
    return (
        "//Generated by tools/make-ebb-title.py; change the tool, not this file.\n"
        f".definelabel m1_ebb_title_map_address ,0x{BG0_MAP_VRAM + MAP_FIRST_ROW * MAP_COLUMNS * 2:X}   // BG0's map, row {MAP_FIRST_ROW}\n"
        f".definelabel m1_ebb_title_map_dma     ,0x{DMA_ENABLE | MAP_ROWS * MAP_COLUMNS:X}   // DMA3 control: {MAP_ROWS * MAP_COLUMNS} halfwords\n")


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    base = Path(sys.argv[1]).read_bytes()
    if hashlib.sha1(base).hexdigest() != EBB_SHA1:
        sys.exit("This is not the EarthBound Beginnings (USA, Europe) (Virtual Console) ROM (SHA-1 " + EBB_SHA1 + ")")
    titled = apply_ips(base, Path(sys.argv[2]).read_bytes())
    if hashlib.sha1(titled).hexdigest() != TITLED_SHA1:
        sys.exit("This is not NewTitle_BigSubtitle.ips: the patched ROM's SHA-1 is " + hashlib.sha1(titled).hexdigest())
    gba = Path(sys.argv[3] if len(sys.argv) == 4 else REPO / "bin" / "m12fresh.gba").read_bytes()
    for name, data in zip(("gfx-a", "gfx-b", "map", "card-2"), build(base, titled, gba)):
        (DATA / f"m1-ebb-title-{name}.bin").write_bytes(data)
        print(f"m1-ebb-title-{name}.bin: {len(data)} bytes")
    (DATA / "m1-ebb-title-map.asm").write_text(map_asm())


if __name__ == "__main__":
    main()
