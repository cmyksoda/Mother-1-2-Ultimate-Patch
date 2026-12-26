#!/usr/bin/env python3
"""Gives a few MOTHER 2 songs their SNES tempo, instrument envelopes and one instrument wave back.

Reads tools/music-restore.tsv and writes src/m2-music-restore.asm and src/data/m2-music-restore.bin.
Run with -h for the arguments."""
import argparse
import importlib.util
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I does not look next to the script
from song_tracks import REPO, ROM_BASE, SONG_TABLE, TEMPO, VOICE, all_tracks, play, read_rows, song_header, u32  # noqa: E402

WAVE_ROM = 0xD10000    # unused ROM offsets 0xD10000-0xD5FFFF are left to music work; this tool takes the start
INST_TABLE, DIR_TABLE = 0x6E00, 0x6C00  # addresses in SPC RAM


def load_channels_tool():
    """make-music-channels.py, for its SNES pack reader."""
    spec = importlib.util.spec_from_file_location("channels", REPO / "tools" / "make-music-channels.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def moved_tracks():
    """(song, track) of every track that make-music-tracks.py moves, and (song, voice) of every voice it gives a new key."""
    moved, keyed = set(), set()

    def key_row(_label, song, track, voice, *_):
        moved.add((int(song), int(track)))
        keyed.add((int(song), int(voice)))

    read_rows("music-keys.tsv", key_row)
    read_rows("music-commands.tsv", lambda _label, song, track, *_: moved.add((int(song), int(track))))
    return moved, keyed


def main():
    parser = argparse.ArgumentParser(description="Tempo, envelope and wave fixes for MOTHER 2 songs, from music-restore.tsv.")
    parser.add_argument("snes_rom", type=Path,
                        help="the Japanese MOTHER 2 SNES ROM (read only; the GBA songs were made from it)")
    parser.add_argument("gba_rom", type=Path, nargs="?", default=REPO / "bin" / "m12fresh.gba",
                        help="the game built without this change")
    args = parser.parse_args()
    channels = load_channels_tool()
    snes = args.snes_rom.read_bytes()
    snes = snes[0x200:] if len(snes) % 0x8000 == 0x200 else snes
    rom = args.gba_rom.read_bytes()
    tracks = all_tracks(rom)
    moved, keyed = moved_tracks()
    waves, lines = bytearray(), []

    def write(at, kind, values, song, change):
        lines.append(f".org 0x{ROM_BASE + at:X} :: {kind} {values} //song {song} {change}")

    def voicegroup(song):
        return u32(rom, song_header(rom, song) + 4) - ROM_BASE

    group_ends = {voicegroup(song) for song, _ in tracks} | {SONG_TABLE}  # a group ends where the next one or the song table starts
    played = {voicegroup(song) + 12 * token.args[0]
              for (song, _), start in tracks.items() for _, token in play(rom, start) if token.cmd == VOICE}
    changed, copies, originals = set(), set(), set()  # voice records: changed by any row, made by copy rows, copied by them

    def voice_record(song, voice):
        """Offset of a 12-byte voice record: type, key, length, pan, wave pointer, attack, decay, sustain, release."""
        group = voicegroup(song)
        voices = (min(end for end in group_ends if end > group) - group) // 12
        assert 0 <= voice < voices, f"the song has no voice {voice}, its voices go from 0 to {voices - 1}"
        return group + 12 * voice

    def tempo(song, _, old, new, _why):
        assert (song, 0) not in moved, "track 0 of the song moves, and its TEMPO command with it"
        start = tracks[song, 0]
        at, value = next((start + token.args_off, token.args[0]) for _, token in play(rom, start) if token.cmd == TEMPO)
        assert value == int(old), f"the song's first TEMPO is {value}"
        write(at, ".byte", f"0x{int(new):02X}", song, f"TEMPO {old} -> {new}")

    def envelope(song, voice, attack, decay, sustain, release, _why):
        record = voice_record(song, int(voice))
        assert record not in changed, f"another row changes voice {voice} already"
        changed.add(record)
        old, new = [*rom[record + 8:record + 12]], [int(attack), int(decay), int(sustain), int(release)]
        assert all(0 <= value <= 255 for value in new), "the envelope's values go from 0 to 255"
        write(record + 8, ".byte", ",".join(map(str, new)), song, f"voice {voice} attack/decay/sustain/release {old} -> {new}")

    def copy(song, voice, source, *envelope_and_why):
        at, original = voice_record(song, int(voice)), voice_record(song, int(source))
        assert at not in played, f"a song plays voice {voice}, so it can't become a copy"
        originals.add(original)
        copies.add(at)
        assert not originals & copies, "a copy can't be copied itself"
        write(at, ".byte", ",".join(map(str, rom[original:original + 8])), song, f"voice {voice} becomes a copy of voice {source}")
        envelope(song, voice, *envelope_and_why)

    def wave(song, voice, instrument, rate, *envelope_and_why):
        assert (song, int(voice)) not in keyed, "music-keys.tsv has a row for this voice, measured on its old wave"
        pcm, loop_start = snes_wave(channels.load_snes_ram(snes, song), int(instrument))
        write(voice_record(song, int(voice)) + 4, "dw", f"0x{ROM_BASE + WAVE_ROM + len(waves):X}", song,
              f"voice {voice}: SNES instrument {instrument}, {len(pcm)} samples, loop from {loop_start}, {float(rate):.0f} Hz")
        waves.extend(gba_wave(pcm, loop_start, float(rate)))
        envelope(song, voice, *envelope_and_why)

    kinds = {"tempo": tempo, "envelope": envelope, "copy": copy, "wave": wave}

    def restore_row(_label, kind, song, *columns):
        assert (int(song), 0) in tracks, "there is no such song"
        kinds[kind](int(song), *columns)

    read_rows("music-restore.tsv", restore_row, song_column=1)
    if waves:
        lines.insert(0, f".org 0x{ROM_BASE + WAVE_ROM:X} :: .incbin \"data/m2-music-restore.bin\"")
    (REPO / "src" / "data" / "m2-music-restore.bin").write_bytes(waves)
    header = ["// Generated by tools/make-music-restore.py from tools/music-restore.tsv; change those, not this file.",
              "// Tempo, envelope and wave fixes measured against the real SNES.", ""]
    (REPO / "src" / "m2-music-restore.asm").write_text("\n".join(header + lines) + "\n")
    print(f"{len(lines)} lines, {len(waves)} bytes of wave data")


if __name__ == "__main__":
    main()
