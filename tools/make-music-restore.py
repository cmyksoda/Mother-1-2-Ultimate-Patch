#!/usr/bin/env python3
"""Fixes found against the real SNES for a few MOTHER 2 songs: a tempo byte, a track volume, instrument envelopes and one instrument wave.

Reads tools/music-restore.tsv; writes src/m2-music-restore.asm and src/data/m2-music-restore.bin. Run with -h for the arguments."""
import argparse
import importlib.util
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROM_BASE = 0x8000000
SONG_TABLE = 0x10B530  # 8-byte entries: header pointer, two player numbers
WAVE_ROM = 0xD10000    # unused ROM offsets 0xD10000-0xD5FFFF are left to music work; this tool takes the start
INST_TABLE, DIR_TABLE = 0x6E00, 0x6C00  # addresses in SPC RAM
TEMPO = 0xBB
TRACK_HEAD = 24  # bytes at the start of a track searched for its TEMPO command
FINE, GOTO, PATT, PEND, REPT, MEMACC, VOL, XCMD, EOT, TIE = 0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB9, 0xBE, 0xCD, 0xCE, 0xCF
ONE_ARG = {0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xC1, 0xC2, 0xC3, 0xC4, 0xC5, 0xC8}
NOTE_ARG_LIMITS = (0x80, 0x80, 0x04)  # key, velocity, extra gate time
CLOCKS = list(range(25)) + [28, 30, 32, 36, 40, 42, 44, 48, 52, 54, 56, 60, 64, 66, 68, 72, 76, 78, 80, 84, 88, 90, 92, 96]  # ticks of the wait commands 0x80-0xB0


def load_channels_tool():
    """make-music-channels.py, for its SNES pack reader."""
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("channels", REPO / "tools" / "make-music-channels.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


class Gba:
    def __init__(self, path):
        self.data = path.read_bytes()

    def header(self, song):
        """(offset of the song header, offset of its voicegroup, offsets of its tracks)."""
        head = u32(self.data, SONG_TABLE + 8 * song) - ROM_BASE
        tracks = [u32(self.data, head + 8 + 4 * i) - ROM_BASE for i in range(self.data[head])]
        return head, u32(self.data, head + 4) - ROM_BASE, tracks

    def record(self, song, voice):
        """Offset of the 12-byte voice record (type, key, length, pan, wave pointer, attack, decay, sustain, release)."""
        _, group, _ = self.header(song)
        return group + 12 * voice

    def volume_byte(self, song, track, tick, old):
        """Offset of the argument of the VOL command at `tick` of a track, which must hold `old`."""
        hits = [at for t, at, value in volume_args(self.data, self.header(song)[2][track]) if t == tick and value == old]
        assert len(hits) == 1, f"song {song} track {track}: no single VOL {old} at tick {tick}"
        return hits[0]

    def tempo_byte(self, song, old):
        """Offset of the TEMPO argument at the start of the song's first track."""
        track = self.header(song)[2][0]
        hits = [track + i + 1 for i in range(TRACK_HEAD) if self.data[track + i] == TEMPO and self.data[track + i + 1] == old]
        assert len(hits) == 1, f"song {song}: no single TEMPO {old} at the start of track 0"
        return hits[0]


def volume_args(data, track):
    """Run a track the way the engine does until its first GOTO or FINE; returns [(tick, offset of the argument, value)] of its VOL commands."""
    found, status, stack, counts = [], None, [], {}
    tick, p = 0, track
    for _ in range(1_000_000):
        cmd = data[p]
        if cmd >= 0x80:
            p += 1
        else:
            cmd = status
        if cmd >= 0xBD:
            status = cmd
        if 0x80 <= cmd <= 0xB0:
            tick += CLOCKS[cmd - 0x80]
        elif cmd in (FINE, GOTO):
            break
        elif cmd == PATT:
            stack.append(p + 4)
            p = u32(data, p) - ROM_BASE
        elif cmd == PEND:
            p = stack.pop() if stack else p
        elif cmd == REPT:
            counts[p] = counts.get(p, 0) + 1
            if data[p] == 0 or counts[p] < data[p]:
                p = u32(data, p + 1) - ROM_BASE
            else:
                del counts[p]
                p += 5
        elif cmd == MEMACC:
            p += 3
        elif cmd == XCMD:
            p += 2
        elif cmd in ONE_ARG:
            if cmd == VOL:
                found.append((tick, p, data[p]))
            p += 1
        elif cmd == EOT:
            p += data[p] < 0x80
        elif cmd >= TIE:
            args = 0
            while args < 3 and data[p] < NOTE_ARG_LIMITS[args]:
                p += 1
                args += 1
        else:
            raise AssertionError(f"unknown command {cmd:#x} at {p:#x}")
    return found


def decode_blocks(ram, start, loop, count):
    """`count` BRR blocks from `start`, jumping to `loop` after a block that ends a looping sample."""
    out, p1, p2, pos = [], 0, 0, start
    for _ in range(count):
        header = ram[pos]
        shift, mode = header >> 4, (header >> 2) & 3
        for byte in ram[pos + 1:pos + 9]:
            for nib in (byte >> 4, byte & 15):
                nib -= 16 if nib >= 8 else 0
                s = (nib << shift) >> 1 if shift <= 12 else (-2048 if nib < 0 else 0)
                if mode == 1:
                    s += p1 + ((-p1) >> 4)
                elif mode == 2:
                    s += (p1 << 1) + ((-((p1 << 1) + p1)) >> 5) - p2 + (p2 >> 4)
                elif mode == 3:
                    s += (p1 << 1) + ((-(p1 + (p1 << 2) + (p1 << 3))) >> 6) - p2 + (((p2 << 1) + p2) >> 4)
                s = max(-32768, min(32767, s))
                s = ((s << 1) & 0xFFFF) - (0x10000 if (s << 1) & 0x8000 else 0)
                s >>= 1
                p2, p1 = p1, s
                out.append(s)
        pos = loop if header & 3 == 3 else pos + 9
    return out


def snes_wave(ram, inst):
    """(PCM, loop start): the sample once through, then one cycle of the loop in its steady state.

    The first pass of a loop block is decoded from the block before it, later passes from the loop's own end, so they differ."""
    srcn, = ram[INST_TABLE + 6 * inst:INST_TABLE + 6 * inst + 1]
    start, loop = struct.unpack_from("<HH", ram, DIR_TABLE + 4 * (srcn & 0x1F if srcn & 0x80 else srcn))
    blocks, pos = 1, start
    while not ram[pos] & 1:
        pos += 9
        blocks += 1
    assert ram[pos] & 2, "the SNES sample does not loop"
    loop_blocks = (pos - loop) // 9 + 1
    first = decode_blocks(ram, start, loop, blocks)
    steady = decode_blocks(ram, start, loop, blocks + 8 * loop_blocks)[-16 * loop_blocks:]
    return first + steady, len(first)


def gba_wave(pcm, loop_start, rate_hz):
    """Looping 8-bit direct-sound wave scaled to full range: type 0, loop flag 0x4000, rate in 1/1024 Hz, loop start, size, samples."""
    scale = 127.0 / max(abs(s) for s in pcm)
    data = bytes(max(-128, min(127, round(s * scale))) & 0xFF for s in pcm)
    body = struct.pack("<HHIII", 0, 0x4000, round(rate_hz * 1024), loop_start, len(pcm)) + data
    return body + bytes(-len(body) % 4)


def read_table(path):
    rows = []
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            rows.append(line.split("\t"))
    return rows


def main():
    parser = argparse.ArgumentParser(description="Tempo, envelope and wave fixes for MOTHER 2 songs, from tools/music-restore.tsv.")
    parser.add_argument("snes_rom", type=Path, help="the Japanese MOTHER 2 SNES ROM (read only; the GBA songs were made from it)")
    parser.add_argument("gba_rom", type=Path, nargs="?", default=REPO / "bin" / "m12fresh.gba", help="the game built without this change")
    args = parser.parse_args()
    channels = load_channels_tool()
    jp = args.snes_rom.read_bytes()
    jp = jp[0x200:] if len(jp) % 0x8000 == 0x200 else jp
    gba = Gba(args.gba_rom)
    keys = {tuple(r[:3]) for r in read_table(REPO / "tools" / "music-keys.tsv")} if (REPO / "tools" / "music-keys.tsv").exists() else set()
    blob, lines = bytearray(), []
    for kind, song, voice, *rest in read_table(REPO / "tools" / "music-restore.tsv"):
        song = int(song)
        if kind == "tempo":
            old, new = int(rest[0]), int(rest[1])
            assert not any(k[0] == str(song) for k in keys), f"song {song} has music-keys rows: its track moved, so the TEMPO byte moved too"
            at = gba.tempo_byte(song, old)
            lines.append(f".org 0x{ROM_BASE + at:X} :: .byte 0x{new:02X} //song {song} TEMPO {old} -> {new}")
            continue
        if kind == "volume":
            tick, old, new = (int(x) for x in rest[:3])
            assert not any(k[0] == str(song) and k[1] == voice for k in keys), f"song {song} track {voice} has music-keys rows: the track moved, so the VOL byte moved too"
            at = gba.volume_byte(song, int(voice), tick, old)
            lines.append(f".org 0x{ROM_BASE + at:X} :: .byte 0x{new:02X} //song {song} track {voice} VOL {old} -> {new} at tick {tick}")
            continue
        voice = int(voice)
        record = gba.record(song, voice)
        if kind == "envelope":
            adsr = [int(x) for x in rest[:4]]
        else:
            inst, rate = int(rest[0]), float(rest[1])
            assert not any(k[0] == str(song) and k[2] == str(voice) for k in keys), f"song {song} voice {voice} has music-keys rows measured on the old wave"
            adsr = [int(x) for x in rest[2:6]]
            ram = channels.load_snes_ram(jp, song)
            pcm, loop_start = snes_wave(ram, inst)
            lines.append(f".org 0x{ROM_BASE + record + 4:X} :: dw 0x{ROM_BASE + WAVE_ROM + len(blob):X} //song {song} voice {voice}: SNES instrument {inst}, {len(pcm)} samples, loop from {loop_start}, {rate:.0f} Hz")
            blob += gba_wave(pcm, loop_start, rate)
        old = list(gba.data[record + 8:record + 12])
        lines.append(f".org 0x{ROM_BASE + record + 8:X} :: .byte {','.join(str(x) for x in adsr)} //song {song} voice {voice} attack/decay/sustain/release {old} -> {adsr}")
    if blob:
        lines.insert(0, f".org 0x{ROM_BASE + WAVE_ROM:X} :: .incbin \"data/m2-music-restore.bin\"")
    (REPO / "src" / "data" / "m2-music-restore.bin").write_bytes(blob)
    header = ["// Generated by tools/make-music-restore.py from tools/music-restore.tsv; change those, not this file.",
              "// Tempo, envelope and wave fixes measured against the real SNES.", ""]
    (REPO / "src" / "m2-music-restore.asm").write_text("\n".join(header + lines) + "\n")
    print(f"{len(lines)} lines, {len(blob)} bytes of wave data")


if __name__ == "__main__":
    main()
