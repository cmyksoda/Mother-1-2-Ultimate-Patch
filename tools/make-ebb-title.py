#!/usr/bin/env python3
"""Build src/data/m1-ebb-title-*.bin: EarthBound Beginnings' title screen, drawn by MOTHER 1's own title routine.

Usage: make-ebb-title.py EBB_NES_ROM [GBA_ROM]
EBB_NES_ROM is the Wii U Virtual Console release (SHA-1 f338af0a...). GBA_ROM defaults to bin/m12fresh.gba (the unpatched game).

MOTHER 1's title code is the Famicom game's: NES 2bpp tiles unpacked to BG tile ids, NES color numbers, and nametable bytes.
EBB's title is the same kind of data, so its tiles come straight from the cartridge's CHR ROM, under the MMC3 bank settings the
title and the two credit cards run with. Those banks and the nametable rows below were read once from an emulator's PPU.
The GBA keeps its own second copyright line, "Program: (C) 2003 Nintendo".

Writes: gfx-a (48 tiles for BG ids 0-0x2F), gfx-b (128 tiles for ids 0x80-0xFF), map (the title's 12 rows from map row 6),
card-2 (the second credit card's 6 rows from map row 7).
"""
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "src" / "data"

EBB_SHA1 = "f338af0af0058dc692d6003e04b4094bb324d2c5"
NES_HEADER, PRG_BANK, CHR_KB, TILE = 16, 0x4000, 0x400, 16
# MMC3 1 KB CHR banks behind each 64-tile slice of the BG pattern table: first tile id of the slice -> bank
TITLE_BANKS = {0x00: 0x7C, 0x40: 0x41, 0x80: 0xD8, 0xC0: 0xD9}
CARD_BANKS = {0x80: 0x40, 0xC0: 0x41}

# MOTHER 1's title routine
A_TILES, B_TILES, B_BASE = 0x30, 0x80, 0x80   # BG tile ids 0-0x2F and 0x80-0xFF are unpacked from two blobs
TABLE_ORIGIN = 0xF2A0F0                       # title map (ROM offset), 12 rows of 32 from map row 6
PROGRAM_ROWS = range(10, 12)                  # the table rows holding "Program: (C) 2003 Nintendo", and the descender of its g
BLOB_A_ORIGIN = 0xF6371C                      # the GBA's copyright tiles (ROM offset)
PROGRAM_TILES = range(0x18, 0x30)
CARD_BUFFER_ROWS = 6                          # the credit cards are 6 rows of 32 at map row 7

# The logo: (nametable row, column, tile ids) of the cartridge's title. The GBA draws it one column left (the NES crops its
# left 8 pixels, and the Earth sprites already sit there) and two rows up, to leave room for the program line below.
LOGO = [
    (8, 8, range(0x90, 0x9D)), (9, 8, range(0xA0, 0xAD)), (10, 8, range(0xB0, 0xC0)), (11, 8, range(0xC0, 0xD0)),
    (12, 8, range(0xD0, 0xDF)), (13, 8, range(0xE0, 0xEF)), (14, 8, range(0xF0, 0xFF)),
]
LOGO_COLUMN_SHIFT, LOGO_ROW_SHIFT = -1, -2
COPYRIGHT = (7, [0x43, 0x44, 0x45, 0x46, 0x47, 0x70, 0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x6F, 0x53, 0x54, 0x55, 0x56, 0x57])
COPYRIGHT_TABLE_ROW = 9

# The second credit card: EBB puts "presented by" above the line and the name below (the GBA had the name above and "presents" below).
# Entries are (buffer row, column, tile ids). The first card is the same in both games and stays as the game draws it.
CARD_2 = [
    (0, 13, [0xD9, 0xDA, 0xDB, 0xDC, 0xDD, 0xDE, 0xCE, 0xCF]), (1, 13, [0xD8]), (1, 20, [0xDF]),
    (2, 0, [0xCC] * 21), (4, 8, list(range(0xF3, 0x100))),
]
CARD_1_TILES = [0xC8, 0xC9, 0xCA, 0xCB, 0xCC, 0xCD, 0xCE, 0xCF, 0xD8, 0xDF, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8]


def chr_tile(rom, banks, tile_id):
    first = max(slice_start for slice_start in banks if slice_start <= tile_id)
    chr_start = NES_HEADER + rom[4] * PRG_BANK
    start = chr_start + banks[first] * CHR_KB + (tile_id - first) * TILE
    return rom[start:start + TILE]


def place(buffer, row, column, tile_ids):
    for i, tile_id in enumerate(tile_ids):
        buffer[row * 32 + column + i] = tile_id


def build(rom, gba):
    blob_a = bytearray(A_TILES * TILE)
    blob_b = bytearray(B_TILES * TILE)

    # Blob B: the credit card tiles keep their ids (the game's code and the second card name them); the logo takes the free ids.
    card_ids = sorted(set(CARD_1_TILES) | {t for _, _, ids in CARD_2 for t in ids})
    for tile_id in card_ids:
        start = (tile_id - B_BASE) * TILE
        blob_b[start:start + TILE] = chr_tile(rom, CARD_BANKS, tile_id)
    free_b = iter(i for i in range(B_BASE, B_BASE + B_TILES) if i not in card_ids)
    free_a = iter(range(1, PROGRAM_TILES.start))
    assigned = {bytes(TILE): 0}

    def allocate(tile, blob, base, free_ids):
        if tile not in assigned:
            assigned[tile] = next(free_ids)
            start = (assigned[tile] - base) * TILE
            blob[start:start + TILE] = tile
        return assigned[tile]

    # The first four table rows are drawn with ids 1-0x7F moved up by 0x80 and recolored, so the logo's ids all sit in blob B
    table = bytearray(12 * 32)
    for nt_row, nt_column, tile_ids in LOGO:
        row = nt_row + LOGO_ROW_SHIFT - 6
        for i, tile_id in enumerate(tile_ids):
            tile = chr_tile(rom, TITLE_BANKS, tile_id)
            table[row * 32 + nt_column + LOGO_COLUMN_SHIFT + i] = allocate(tile, blob_b, B_BASE, free_b)

    # Blob A: the cartridge's copyright line from id 1, then the GBA's own program line where the table already expects it
    copyright_column, copyright_ids = COPYRIGHT
    for i, tile_id in enumerate(copyright_ids):
        tile = chr_tile(rom, TITLE_BANKS, tile_id)
        table[COPYRIGHT_TABLE_ROW * 32 + copyright_column + LOGO_COLUMN_SHIFT + i] = allocate(tile, blob_a, 0, free_a)
    for tile_id in PROGRAM_TILES:
        start = BLOB_A_ORIGIN + tile_id * TILE
        blob_a[tile_id * TILE:(tile_id + 1) * TILE] = gba[start:start + TILE]
    for row in PROGRAM_ROWS:
        table[row * 32:(row + 1) * 32] = gba[TABLE_ORIGIN + row * 32:TABLE_ORIGIN + (row + 1) * 32]

    card_2 = bytearray(CARD_BUFFER_ROWS * 32)
    for row, column, tile_ids in CARD_2:
        place(card_2, row, column, tile_ids)
    return blob_a, blob_b, table, card_2


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    rom = Path(sys.argv[1]).read_bytes()
    if hashlib.sha1(rom).hexdigest() != EBB_SHA1:
        sys.exit("This is not the EarthBound Beginnings (USA, Europe) (Virtual Console) ROM (SHA-1 " + EBB_SHA1 + ")")
    gba = Path(sys.argv[2] if len(sys.argv) == 3 else REPO / "bin" / "m12fresh.gba").read_bytes()
    for name, data in zip(("gfx-a", "gfx-b", "map", "card-2"), build(rom, gba)):
        (DATA / f"m1-ebb-title-{name}.bin").write_bytes(data)
        print(f"m1-ebb-title-{name}.bin: {len(data)} bytes")


if __name__ == "__main__":
    main()
