#!/usr/bin/env python3
"""Build src/m2-music-keys.asm and src/data/m2-music-keys.bin from tools/music-keys.tsv: per-track voice shifts.

Usage: make-music-keys.py [GBA_ROM]; GBA_ROM defaults to bin/m12fresh.gba, the unpatched game.
Shifts are per track because one voice can play right in one track and an octave off in the next.
"""
import struct
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROM_BASE = 0x08000000
SONG_TABLE = 0x10B530  # 8-byte entries: header pointer, then two group bytes
FREE_BASE, FREE_END = 0xD60000, 0xD80000  # 0xFF in the unpatched game; 0xD10000-0xD5FFFF is left to other music work
CLOCKS = list(range(25)) + [28, 30, 32, 36, 40, 42, 44, 48, 52, 54, 56, 60,
                            64, 66, 68, 72, 76, 78, 80, 84, 88, 90, 92, 96]

FINE, GOTO, PATT, PEND, REPT, MEMACC = 0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB9
KEYSH, VOICE, TUNE, XCMD, EOT, TIE = 0xBC, 0xBD, 0xC8, 0xCD, 0xCE, 0xCF
ONE_ARG = {0xBA, 0xBB, KEYSH, VOICE, 0xBE, 0xBF, 0xC0, 0xC1, 0xC2, 0xC3, 0xC4, 0xC5, TUNE}
NOTE_ARG_LIMITS = (0x80, 0x80, 0x04)  # key, velocity, extra gate time
TUNE_CENTER = 64
PREFIX = -2        # Token.off of commands put at the track start; jumps back to the start skip them
BEFORE_VOICE = -1  # Token.off of commands put in front of a VOICE; jumps to the VOICE run them


@dataclass
class Token:
    off: int            # offset from the track start in the original, or PREFIX / BEFORE_VOICE
    cmd: int
    implicit: bool      # the command byte is left out (running status)
    args: list = field(default_factory=list)
    target: int = None  # absolute address of a GOTO / PATT / REPT


def u32(data, o):
    return struct.unpack_from("<I", data, o)[0]


def signed(v):
    return v - 256 if v >= 128 else v


def read_args(data, p, cmd, tok):
    """Fill `tok` with the arguments of `cmd` found at `p`; returns the position after them."""
    if cmd in (GOTO, PATT):
        tok.target = u32(data, p)
        return p + 4
    if cmd == REPT:
        tok.args, tok.target = [data[p]], u32(data, p + 1)
        return p + 5
    if cmd == MEMACC:
        tok.args = list(data[p:p + 3])
        return p + 3
    if cmd in ONE_ARG:
        tok.args = [data[p]]
        return p + 1
    if cmd == XCMD:
        tok.args = list(data[p:p + 2])
        return p + 2
    if cmd == EOT:
        if data[p] < 0x80:
            tok.args = [data[p]]
        return p + len(tok.args)
    if cmd >= TIE:
        while len(tok.args) < 3 and data[p] < NOTE_ARG_LIMITS[len(tok.args)]:
            tok.args.append(data[p])
            p += 1
        return p
    assert cmd in (FINE, PEND) or 0x80 <= cmd <= 0xB0, "unknown command %#x" % cmd
    return p


def parse_track(data, start, end):
    """Split one track into commands, with running status the way the engine does it.

    Returns the commands and the padding bytes some tracks have before the next 4-aligned block.
    """
    tokens, status, p = [], None, start
    while p < end:
        if tokens and tokens[-1].cmd in (FINE, GOTO) and end - p < 4 and max(data[p:end]) < 0x80:
            break
        implicit = data[p] < 0x80
        assert not implicit or status is not None, "data byte before any command at %#x" % p
        tok = Token(p - start, status if implicit else data[p], implicit)
        p += 0 if implicit else 1
        if tok.cmd >= VOICE:
            status = tok.cmd
        p = read_args(data, p, tok.cmd, tok)
        tokens.append(tok)
    assert p <= end, "track does not end on a command boundary"
    return tokens, p


def simulate(data, start, limit=None):
    """Run a track like the engine. Returns events (tick, cmd, args, voice, keysh, tune, key) and the first GOTO's tick.

    Without a limit it stops at the first GOTO; with one it keeps looping until that tick.
    """
    events, voice, keysh, tune, key = [], 0, 0, TUNE_CENTER, 60
    t, p, status, stack, counts, loop_tick = 0, start, None, [], {}, None
    for _ in range(2_000_000):
        if limit is not None and t >= limit:
            break
        cmd = data[p]
        if cmd >= 0x80:
            p += 1
        else:
            cmd = status
        if cmd >= VOICE:
            status = cmd
        if 0x80 <= cmd <= 0xB0:
            t += CLOCKS[cmd - 0x80]
        elif cmd == FINE:
            break
        elif cmd == GOTO:
            loop_tick = t if loop_tick is None else loop_tick
            if limit is None:
                break
            p = u32(data, p) - ROM_BASE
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
            arg, p = data[p], p + 1
            voice = arg if cmd == VOICE else voice
            keysh = signed(arg) if cmd == KEYSH else keysh
            tune = arg if cmd == TUNE else tune
            events.append((t, cmd, (arg,), voice, keysh, tune, key))
        else:
            tok = Token(0, cmd, True)
            p = read_args(data, p, cmd, tok)
            key = tok.args[0] if tok.args and cmd >= TIE else key
            events.append((t, cmd, tuple(tok.args), voice, keysh, tune, key))
    return events, loop_tick


class Track:
    """The bytes and commands of one track of one song."""

    def __init__(self, rom, header, index):
        pointers = struct.unpack_from("<%dI" % rom[header], rom, header + 8)
        self.start = pointers[index] - ROM_BASE
        region_end = min(x for x in [p - ROM_BASE for p in pointers] + [header] if x > self.start)
        self.pointer_at = header + 8 + 4 * index
        self.tokens, self.end = parse_track(rom, self.start, region_end)


def reachable_states(tokens, start_addr):
    """Per token index: every (voice, keysh, tune) the track can be in when it gets there (REPT may go either way)."""
    index = {t.off: i for i, t in enumerate(tokens)}
    seen, entry = set(), defaultdict(set)
    work = [(0, 0, 0, TUNE_CENTER, ())]
    while work:
        state = work.pop()
        i, voice, keysh, tune, stack = state
        if i >= len(tokens) or state in seen:
            continue
        seen.add(state)
        tok = tokens[i]
        entry[i].add((voice, keysh, tune))
        jump = index[tok.target - start_addr] if tok.target is not None else None
        if tok.cmd == VOICE:
            work.append((i + 1, tok.args[0], keysh, tune, stack))
        elif tok.cmd == KEYSH:
            work.append((i + 1, voice, signed(tok.args[0]), tune, stack))
        elif tok.cmd == TUNE:
            work.append((i + 1, voice, keysh, tok.args[0], stack))
        elif tok.cmd == GOTO:
            work.append((jump, voice, keysh, tune, stack))
        elif tok.cmd == PATT:
            work.append((jump, voice, keysh, tune, stack + (i + 1,)))
        elif tok.cmd == PEND:
            work.append((stack[-1], voice, keysh, tune, stack[:-1]) if stack else (i + 1, voice, keysh, tune, stack))
        elif tok.cmd == REPT:
            work += [(i + 1, voice, keysh, tune, stack), (jump, voice, keysh, tune, stack)]
        elif tok.cmd != FINE:
            work.append((i + 1, voice, keysh, tune, stack))
    return entry


def edit_track(track, shifts):
    """The track's commands with the shifts applied (voice -> semitones, tune steps), or None if nothing changes."""
    tokens = track.tokens
    entry = reachable_states(tokens, track.start + ROM_BASE)
    shift_keys = any(k for k, _ in shifts.values())
    shift_tune = any(t for _, t in shifts.values())

    def semitones(voice):
        return shifts.get(voice, (0, 0))[0]

    def steps(voice):
        return shifts.get(voice, (0, 0))[1]

    def commands_for(voice_after, states, off):
        """KEYSH/TUNE that turn the track's current value (original plus the old voice's shift) into the new voice's."""
        out = []
        if shift_keys and any(semitones(v) != semitones(voice_after) for v, _, _ in states):
            current = {k for _, k, _ in states}
            assert len(current) == 1, "KEYSH differs between paths"
            out.append(Token(off, KEYSH, False, [(current.pop() + semitones(voice_after)) & 0xFF]))
        if shift_tune and any(steps(v) != steps(voice_after) for v, _, _ in states):
            current = {t for _, _, t in states}
            assert len(current) == 1, "TUNE differs between paths"
            value = current.pop() + steps(voice_after)
            assert 0 <= value <= 127, "TUNE out of range"
            out.append(Token(off, TUNE, False, [value]))
        return out

    # the engine starts a track on voice 0 with no shift applied yet (voice None stands for "no shift")
    out = commands_for(0, {(None, 0, TUNE_CENTER)}, PREFIX)
    changed = bool(out)
    for i, tok in enumerate(tokens):
        states = entry.get(i, set())
        if tok.cmd == VOICE:
            add = commands_for(tok.args[0], states, BEFORE_VOICE)
            if add:
                tok.implicit, changed = False, True
            out += add
        elif tok.cmd in (KEYSH, TUNE) and states and (shift_keys if tok.cmd == KEYSH else shift_tune):
            moves = {(semitones if tok.cmd == KEYSH else steps)(v) for v, _, _ in states}
            assert len(moves) == 1, "shift differs between paths at +%#x" % tok.off
            if moves != {0}:
                value = (signed(tok.args[0]) if tok.cmd == KEYSH else tok.args[0]) + moves.pop()
                assert (-128 if tok.cmd == KEYSH else 0) <= value <= 127, "shifted command out of range"
                tok = Token(tok.off, tok.cmd, tok.implicit, [value & 0xFF], tok.target)
                changed = True
        out.append(tok)
    return out if changed else None


def encode(tokens, new_start, old_start):
    """Bytes of a command list placed at file offset `new_start`; jumps land on the command they used to."""

    def encoded_size(t):
        arguments = 4 if t.cmd in (GOTO, PATT) else 5 if t.cmd == REPT else len(t.args)
        return arguments + (0 if t.implicit else 1)

    sizes = [encoded_size(t) for t in tokens]
    where, pos, block = {}, 0, None
    for t, size in zip(tokens, sizes):
        if t.off == BEFORE_VOICE and block is None:
            block = pos
        if t.off >= 0:
            where[t.off], block = (pos if block is None else block), None
        pos += size
    data = bytearray()
    for t in tokens:
        if not t.implicit:
            data.append(t.cmd)
        data += bytes(t.args)
        if t.target is not None:
            data += struct.pack("<I", ROM_BASE + new_start + where[t.target - ROM_BASE - old_start])
    return bytes(data)


def check(rom, track, new_data, new_start, shifts):
    """The edited track must play the old track's commands, each note moved by its voice's shift and in key range."""
    _, loop_tick = simulate(rom, track.start)
    limit = None if loop_tick is None else 2 * loop_tick + 100
    old = [e for e in simulate(rom, track.start, limit)[0] if e[1] not in (KEYSH, TUNE)]
    new = [e for e in simulate(new_data, new_start, limit)[0] if e[1] not in (KEYSH, TUNE)]
    assert [e[:4] for e in old] == [e[:4] for e in new], "edited track plays different commands"
    for a, b in zip(old, new):
        assert (b[4] - a[4], b[5] - a[5]) == shifts.get(a[3], (0, 0)), "tick %d: wrong shift" % a[0]
        assert a[1] < TIE or 0 <= b[6] + b[4] <= 127, "tick %d: key out of range" % a[0]


def fix_track(rom, song, index, shifts, cursor):
    """Returns (asm lines, bytes appended to the moved-track block) for one track."""
    header = u32(rom, SONG_TABLE + 8 * song) - ROM_BASE
    track = Track(rom, header, index)
    tokens = edit_track(track, shifts)
    assert tokens is not None, "changes nothing"
    # The edited track is longer, so it moves to free ROM and its song header points there.
    data = encode(tokens, cursor, track.start)
    data += b"\xFF" * (-len(data) % 4)
    check(rom, track, bytes(rom[:cursor]) + data, cursor, shifts)
    label = ", ".join("voice %d %+d st %+d/64" % (v, *s) for v, s in sorted(shifts.items()))
    return ["//song %d track %d: %s (%+d bytes)" % (song, index, label, len(data) - track.end + track.start),
            ".org %#x :: dw %#x" % (ROM_BASE + track.pointer_at, ROM_BASE + cursor)], data


def main():
    rom = Path(sys.argv[1] if len(sys.argv) > 1 else REPO / "bin" / "m12fresh.gba").read_bytes()
    plan = defaultdict(dict)
    for line in (REPO / "tools" / "music-keys.tsv").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            song, track, voice, semitones, steps = (int(x) for x in line.split("\t")[:5])
            plan[song, track][voice] = (semitones, steps)
    assert set(rom[FREE_BASE:FREE_END]) == {0xFF}, "the block for moved tracks is not empty"
    asm, moved, failed = [], bytearray(), 0
    for (song, index), shifts in sorted(plan.items()):
        try:
            lines, data = fix_track(rom, song, index, shifts, FREE_BASE + len(moved))
        except AssertionError as err:
            print("song %d track %d: %s" % (song, index, err))
            failed += 1
            continue
        asm += lines
        moved += data
    if failed:
        sys.exit("%d of %d tracks failed; nothing written" % (failed, len(plan)))
    assert FREE_BASE + len(moved) <= FREE_END, "moved tracks do not fit the block"
    head = ["//Per-track key and tuning fixes for MOTHER 2's songs, made by tools/make-music-keys.py",
            ".org %#x :: .incbin \"data/m2-music-keys.bin\"" % (ROM_BASE + FREE_BASE)]
    (REPO / "src" / "data" / "m2-music-keys.bin").write_bytes(bytes(moved))
    (REPO / "src" / "m2-music-keys.asm").write_text("\n".join(head + asm) + "\n")
    print("%d tracks fixed, %d bytes moved" % (len(plan), len(moved)))


if __name__ == "__main__":
    main()
