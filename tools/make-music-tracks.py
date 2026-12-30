#!/usr/bin/env python3
"""Changes MOTHER 2's song tracks: their notes, volumes, sides, tuning and added commands, all from the tables in tools/.

Reads music-keys.tsv, music-notes.tsv, music-commands.tsv and music-mix.tsv; tools/music-tables.md says what each is for.
Writes src/m2-music-tracks.asm and src/data/m2-music-tracks.bin.

Usage: make-music-tracks.py [GBA_ROM]; GBA_ROM defaults to bin/m12fresh.gba, the unpatched game.
The songs from make-music-channels.py come on top of it, so run that tool first when they change.

SHIFT, VELOCITY, LENGTH, scale and mirror rows change bytes in place. The other rows make a track longer,
so those tracks move to free ROM with all their changes.
"""
import math
import re
import struct
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I does not look next to the script
from snes_music import dsp_pitch  # noqa: E402
from song_tracks import (  # noqa: E402
    BEND, BENDR, CLOCKS, EOT, FINE, GOTO, KEYSH, LFODL, LFOS, MOD, MODT, ONE_ARG, PAN, PATT, PEND, REPO, REPT, ROM_BASE, TEMPO, TIE,
    TUNE, VOICE, VOL, WAIT, Token, all_tracks, play, read_rows, read_token, signed, song_header, u32)

FREE_BASE, FREE_END = 0xDE0000, 0xEE0000  # 0xFF in the unpatched game; the songs of make-music-channels.py lie below
VOL_MIN = 10   # a cut stops here, as a precaution: very quiet tracks can drop out of the mixer
VOL_MAX = 127
TUNE_CENTER = BEND_CENTER = 64
LAST_TICK = 1 << 30  # after the end of every song
EVEN_PITCH = 2143     # the SNES's pitch steps for its note 60 at multiplier 1, from which its scale is even
LONGEST_TRACK = 0x10000  # bytes, more than any track has

CURVE_COMMANDS = {"KEYSH": KEYSH, "VOICE": VOICE, "VOL": VOL, "PAN": PAN, "BEND": BEND, "BENDR": BENDR,
                  "LFOS": LFOS, "LFODL": LFODL, "MOD": MOD, "MODT": MODT, "TUNE": TUNE, "TEMPO": TEMPO}
MOVING_KINDS = {"KEY", "SLIDE", "NOTE", "EARLIER", "LOOP", "RETURN", "REPEAT", "PITCH", "ticks", "tune", *CURVE_COMMANDS}  # rows that make a track longer, so it needs a new place
# commands that change what another one does: a bend goes as far as BENDR says, and a voice's key row is a KEYSH and a TUNE
DEPENDS_ON = {BEND: {BENDR}, VOICE: {KEYSH, TUNE}}
# values a track has before its first command
ENGINE_START = {KEYSH: 0, VOICE: 0, PAN: 64, BEND: BEND_CENTER, BENDR: 2, LFOS: 22, LFODL: 0, MOD: 0, MODT: 0, TUNE: TUNE_CENTER, TEMPO: 75}

PREFIX = -2        # Token.off of commands put at the track start; jumps back to the start skip them
BEFORE_VOICE = -1  # Token.off of commands put in front of a VOICE; jumps to the VOICE run them
LOOP = 0           # Token.cmd that marks where the GOTO of a written-out track lands; not an engine command


# The rows of the tables

@dataclass
class Row:
    """A table row that changes something in a track from tick `first` to tick `last`, both included."""
    label: str  # names the row in messages
    kind: str
    first: int
    last: int

    def __post_init__(self):
        assert 0 <= self.first <= self.last, "the ticks are negative or reversed"

    def covers(self, tick):
        return self.first <= tick <= self.last

    def subject(self):
        """What the row changes; rows with the same subject may not overlap."""
        return (self.kind,)


@dataclass
class Shift(Row):
    """Moves the notes of a voice: a SHIFT row of music-notes.tsv, or a KEY row for all ticks, as music-keys.tsv holds."""
    voice: int
    semitones: int
    steps: int  # of TUNE, 1/64 semitone

    def subject(self):
        return "SHIFT", self.voice


@dataclass
class Velocity(Row):
    """Gives the notes of a voice that have the velocity `old` the velocity `new`."""
    voice: int
    old: int
    new: int

    def __post_init__(self):
        super().__post_init__()
        assert 0 <= self.new <= 127, "a velocity goes from 0 to 127"
        assert self.new != self.old, "the old and the new velocity are the same"

    def subject(self):
        return self.kind, self.voice, self.old


@dataclass
class Length(Row):
    """Holds the notes of a voice that last `old` ticks for `new` ticks instead."""
    voice: int
    old: int
    new: int

    def __post_init__(self):
        super().__post_init__()
        assert self.old in CLOCKS[1:] and self.new in CLOCKS[1:], "the engine has no note of that length"
        assert self.new != self.old, "the old and the new length are the same"

    def subject(self):
        return self.kind, self.voice, self.old


@dataclass
class Pitch(Row):
    """Tunes a voice, and each of its notes as flat as the SNES plays it: dsp_pitch() lowers notes under 19 and cuts every pitch down."""
    voice: int
    note: float  # the SNES note that sounds like the voice's key 60
    multiplier: float
    tune: float  # steps for all the notes

    def subject(self):
        return self.kind, self.voice

    def steps(self, key):
        """What the note of a key adds to TUNE."""
        note = self.note + key - 60
        pitch = dsp_pitch(note, self.multiplier)
        assert pitch, "%s: the SNES can't play its note %g" % (self.label, note)
        flat = 12 * 64 * math.log2(pitch / (EVEN_PITCH * self.multiplier * 2 ** (note / 12 - 5)))
        return round(self.tune + flat)


@dataclass
class Scale(Row):
    """Changes the track's VOL commands by `db` decibels."""
    db: float

    def __post_init__(self):
        super().__post_init__()
        assert math.isfinite(self.db), "the dB have to be a number"


@dataclass
class Curve(Row):
    """One kind of command that goes from the value `start` to `end`."""
    start: int
    end: int

    def __post_init__(self):
        super().__post_init__()
        lowest = {"KEYSH": -128, "TEMPO": 1}.get(self.kind, 0)  # at tempo 0 the song would stand still
        highest = {"MODT": 2, "TEMPO": 255}.get(self.kind, 127)
        for value in (self.start, self.end):
            assert lowest <= value <= highest, "%s goes from %d to %d" % (self.kind, lowest, highest)
        assert self.first < self.last or self.start == self.end, "one tick cannot have two values"

    @property
    def cmd(self):
        return CURVE_COMMANDS[self.kind]

    def value(self, tick):
        share = (tick - self.first) / max(1, self.last - self.first)
        # the SNES engine squares its volumes, so a fade that is even over there is a curve in VOL
        power = 2 if self.cmd == VOL else 1
        low, high = self.start ** (1 / power), self.end ** (1 / power)
        return round((low + (high - low) * share) ** power)


@dataclass
class Slide(Row):
    """The notes that start in the row's ticks go from `start` to `end` semitones off their key.

    Each note waits `delay` ticks and then moves for `length` ticks, like the notes under an SNES pitch envelope."""
    start: float
    end: float
    delay: float
    length: float
    cmd = BEND

    def __post_init__(self):
        super().__post_init__()
        assert all(map(math.isfinite, (self.start, self.end, self.delay, self.length))), "a slide needs plain numbers"
        assert self.delay >= 0 and self.length >= 0, "the delay or the length is negative"

    def semitones(self, age):
        share = (age - self.delay) / max(1, self.length)
        return self.start + (self.end - self.start) * min(1, max(0, share))


@dataclass
class Note(Row):
    """A note that the port left out, held from the first to the last tick."""
    key: int
    velocity: int

    def __post_init__(self):
        super().__post_init__()
        assert self.length in CLOCKS, "the engine has no note of that length"
        assert 0 <= self.key <= 127 and 0 <= self.velocity <= 127, "a key and a velocity go from 0 to 127"

    @property
    def length(self):
        return self.last - self.first + 1


@dataclass
class Earlier(Row):
    """The notes that start in the row's ticks start `ticks` earlier."""
    ticks: int

    def __post_init__(self):
        super().__post_init__()
        assert 0 < self.ticks <= self.first, "the notes can't start before the song does"


@dataclass
class LaterLoop(Row):
    """The track jumps back at tick `last` instead of tick `first` (LOOP), or its loop starts at `last` instead (RETURN)."""

    def __post_init__(self):
        super().__post_init__()
        assert self.first < self.last, "the loop would stay where it is"


@dataclass
class Repeat(Row):
    """The track plays the ticks from `first` up to `last` over and over instead of ending."""

    def __post_init__(self):
        super().__post_init__()
        assert self.first < self.last, "the loop has no length"


@dataclass
class Tune(Row):
    """Moves every note of the track by the same steps of TUNE, on top of what the other rows do."""
    steps: int

    def __post_init__(self):
        super().__post_init__()
        assert self.steps, "less than half a step of TUNE, 1/64 semitone, changes nothing"
        assert 0 <= TUNE_CENTER + self.steps <= 127, "a song can be tuned by -100 to 99 cents"


def of_kind(rows, *kinds):
    return [row for row in rows if row.kind in kinds]


def check_overlaps(rows):
    rows = sorted(rows, key=lambda row: (row.subject(), row.first))
    for a, b in zip(rows, rows[1:]):
        if a.subject() == b.subject():
            # a fade may start at the tick and value where the one before it ends
            goes_on = isinstance(a, Curve) and a.first < a.last == b.first and a.end == b.start
            assert a.last < b.first or goes_on, "%s overlaps %s" % (b.label, a.label)


def read_tables(tracks):
    """({(song, track): its rows}, {song: reverb})."""
    plan, reverbs = defaultdict(list), {}

    def add(song, track, row):
        assert (int(song), int(track)) in tracks, "the game has no such track"
        plan[int(song), int(track)].append(row)

    def key_row(label, song, track, voice, semitones, steps, _why):
        add(song, track, Shift(label, "KEY", 0, LAST_TICK, int(voice), int(semitones), int(steps)))

    def note_row(label, song, track, kind, *numbers_and_why):
        *numbers, _why = numbers_and_why
        row_type = {"SHIFT": Shift, "VELOCITY": Velocity, "LENGTH": Length, "PITCH": Pitch}[kind]
        number = float if kind == "PITCH" else int
        first, last, voice, *rest = numbers
        add(song, track, row_type(label, kind, int(first), int(last), int(voice), *map(number, rest)))

    def command_row(label, song, track, kind, first, last, *numbers_and_why):
        *numbers, _why = numbers_and_why
        row_type = {**dict.fromkeys(CURVE_COMMANDS, Curve), "SLIDE": Slide, "NOTE": Note, "EARLIER": Earlier,
                    "LOOP": LaterLoop, "RETURN": LaterLoop, "REPEAT": Repeat}[kind]
        number = float if kind == "SLIDE" else int
        add(song, track, row_type(label, kind, int(first), int(last), *map(number, numbers)))

    def scale(label, song, track, db, first, last, _why):
        add(song, track, Scale(label, "scale", int(first), int(last), float(db)))

    def mirror(label, song, track, _why):
        add(song, track, Row(label, "mirror", 0, LAST_TICK))

    def reverb(_label, song, value, _why):
        assert (int(song), 0) in tracks, "the game has no such song"
        assert int(song) not in reverbs, "the song has another reverb row"
        assert 0 <= int(value) <= 127, "a reverb goes from 0 to 127"
        reverbs[int(song)] = int(value)

    def whole_song(song, row):
        assert (int(song), 0) in tracks, "the game has no such song"
        for track in [track for other, track in tracks if other == int(song)]:
            add(song, track, row)

    def ticks(label, song, _why):
        whole_song(song, Row(label, "ticks", 0, LAST_TICK))

    def tune(label, song, cents, _why):
        whole_song(song, Tune(label, "tune", 0, LAST_TICK, round(float(cents) * 64 / 100)))

    def mix_row(label, kind, *columns):
        {"scale": scale, "mirror": mirror, "reverb": reverb, "ticks": ticks, "tune": tune}[kind](label, *columns)

    read_rows("music-keys.tsv", key_row)
    read_rows("music-notes.tsv", note_row)
    read_rows("music-commands.tsv", command_row)
    read_rows("music-mix.tsv", mix_row, song_column=1)
    return plan, reverbs


def with_restored_parts(rom):
    """The game with the parts that make-music-channels.py adds: the tables reach them too, and their songs have new headers."""
    rom = bytearray(rom)
    asm = (REPO / "src" / "m2-music-channels.asm").read_text()
    for address, block, word in re.findall(r'^\.org (\w+) :: (?:\.incbin "(.+)"|dw (\w+))', asm, re.M):
        data = (REPO / "src" / block).read_bytes() if block else struct.pack("<I", int(word, 16))
        offset = int(address, 16) - ROM_BASE
        rom[offset:offset + len(data)] = data
    return bytes(rom)


# What a track plays

class Event(NamedTuple):
    """A command that a track runs, and the state it runs in."""
    tick: int
    cmd: int
    args: tuple
    voice: int
    keysh: int
    tune: int
    key: int
    velocity: int


def simulate(data, start, limit=None):
    """The commands of a track as Events, without waits and jumps; `limit` as in play()."""
    voice, keysh, tune, key, velocity = 0, 0, TUNE_CENTER, 60, 127
    for tick, token in play(data, start, limit):
        if token.cmd in ONE_ARG or token.cmd >= EOT:
            voice = token.args[0] if token.cmd == VOICE else voice
            keysh = signed(token.args[0]) if token.cmd == KEYSH else keysh
            tune = token.args[0] if token.cmd == TUNE else tune
            key = token.args[0] if token.args and token.cmd >= EOT else key
            velocity = token.args[1] if len(token.args) > 1 and token.cmd >= TIE else velocity
            yield Event(tick, token.cmd, tuple(token.args), voice, keysh, tune, key, velocity)


def loop_ticks(data, start):
    """(tick a track loops back to, tick of its GOTO), or (None, None) if it ends."""
    first_played = {}
    for tick, token in play(data, start):
        first_played.setdefault(ROM_BASE + start + token.off, tick)
    if token.cmd != GOTO:
        return None, None
    assert token.target in first_played, "the track loops to a place it never played"
    return first_played[token.target], tick


def two_passes(data, start):
    """The tick where a track has played its loop twice, as the limit for play(); None if it ends."""
    loop, end = loop_ticks(data, start)
    return None if end is None else 2 * end - loop


def check_key_range(data, start, rows):
    """The engine clips a key below 0 and plays some over 127, so a slip in a row would only be heard."""
    shifts = of_kind(rows, "KEY", "SHIFT")
    keyshes = sorted(of_kind(rows, "KEYSH"), key=lambda row: row.first)
    for event in simulate(data, start, two_passes(data, start)):
        key = event.key + event.keysh
        if event.cmd >= TIE and not 0 <= key <= 127:
            to_blame = [row for row in shifts if row.voice == event.voice]
            to_blame += [row for row in keyshes if row.first <= event.tick]
            assert not to_blame, "%s: the note at tick %d gets the key %d" % (to_blame[-1].label, event.tick, key)


# Changes in place

def changes_in_place(rom, start, rows):
    """{(offset, name): new value} of the bytes that the SHIFT, VELOCITY, LENGTH, scale and mirror rows change in one track.

    A byte can play many times: patterns play again, and a note leaves out what it shares with the last one.
    So each function here notes what every play of a byte wants, and they have to agree."""
    wanted = defaultdict(dict)  # (offset, name) -> {new value: where it plays}
    want_notes(rom, start, of_kind(rows, "SHIFT", "VELOCITY", "LENGTH"), wanted)
    want_volumes(rom, start, of_kind(rows, "scale"), of_kind(rows, "VOL"), wanted)
    want_pans(rom, start, of_kind(rows, "mirror"), wanted)
    for (offset, name), places in wanted.items():
        assert len(places) == 1, "one %s byte, at %#x, plays at %s" % (name, offset, " and at ".join(places.values()))
    return {byte: value for byte, (value,) in wanted.items() if value != rom[byte[0]]}


def want_notes(rom, start, rows, wanted):
    if not rows:
        return
    loop, end = loop_ticks(rom, start)
    voice = 0
    # (offset, value) of what the next note plays with
    sources = {"key": (None, 60), "velocity": (None, 127), "length": (None, 0), "TUNE": (None, TUNE_CENTER)}
    unused = {row.label for row in rows}
    # a TUNE lasts until the next one, past the loop too, so the loop plays twice
    for tick, token in play(rom, start, two_passes(rom, start)):
        args_at = start + token.args_off
        place = "tick %d" % tick
        if end is not None and tick >= end:
            tick -= end - loop
            place = "tick %d after the loop" % tick
        if token.cmd == VOICE:
            voice = token.args[0]
        elif token.cmd == TUNE:
            sources["TUNE"] = args_at, token.args[0]
        elif token.cmd == EOT and token.args:
            tied = [row.label for row in of_kind(rows, "SHIFT") if row.voice == voice]
            assert not tied, "%s: the tied note that ends at tick %d names its key again, which the row can't change" % (tied[0], tick)
            sources["key"] = None, token.args[0]
        if token.cmd < TIE:
            continue
        if not token.implicit:
            sources["length"] = start + token.off, CLOCKS[token.cmd - TIE]
        sources.update(zip(("key", "velocity"), enumerate(token.args, args_at)))
        old = {name: value for name, (_, value) in sources.items()}
        new, applied = shifted_note(rows, tick, voice, old)
        unused -= {row.label for row in applied}
        place += " (%s)" % (applied[0].label if applied else "no row")
        for name, (offset, _) in sources.items():
            value = new[name]
            assert 0 <= value <= 127, "%s: the %s becomes %d" % (place, name, value)
            assert offset or value == old[name], "%s: the note has no %s byte of its own" % (place, name)
            if name == "length":
                name, value = "note command", TIE + CLOCKS.index(value)
            if offset:
                wanted[offset, name].setdefault(value, place)
    assert not unused, "%s: no note there to change" % min(unused, default="")


def shifted_note(rows, tick, voice, note):
    """What the rows make of a note {"key", "velocity", "length", "TUNE": value}, and the rows that apply to it."""
    applied = [row for row in rows if row.voice == voice and row.covers(tick)
               and (row.kind == "SHIFT" or row.old == note[row.kind.lower()])]
    note = dict(note)
    for row in applied:
        if row.kind == "SHIFT":
            note["key"] += row.semitones
            note["TUNE"] += row.steps
        else:
            note[row.kind.lower()] = row.new
    return note, applied


def want_volumes(rom, start, rows, curves, wanted):
    """`curves` are the VOL rows, which replace the track's own VOL commands in their ticks."""
    if not rows:
        return
    volumes = [(tick, start + token.args_off, token.args[0]) for tick, token in play(rom, start) if token.cmd == VOL]
    for row in rows:
        ticks = {tick for tick, _, _ in volumes if row.covers(tick)}
        assert ticks, "%s: there is no VOL command in those ticks" % row.label
        replaced = {tick for tick in ticks for curve in curves if curve.covers(tick)}
        assert ticks != replaced, "%s: VOL rows of music-commands.tsv replace all it changes" % row.label
        old = {at: value for tick, at, value in volumes if row.covers(tick)}
        new = scaled(old, row.db)
        assert new != old, "%s: it changes no volume" % row.label
        for tick, at, _ in volumes:
            if row.covers(tick):
                wanted[at, "VOL"].setdefault(new[at], "tick %d (%s)" % (tick, row.label))
    for tick, at, value in volumes:
        if not any(row.covers(tick) for row in rows):
            wanted[at, "VOL"].setdefault(value, "tick %d (no row)" % tick)


def scaled(volumes, db):
    """{key: VOL} changed by `db` decibels.

    A boost stops where the loudest VOL reaches the maximum, so the volume steps keep their ratios."""
    db = min(db, 20 * math.log10(VOL_MAX / max(1, *volumes.values())))
    new = {key: round(value * 10 ** (db / 20)) for key, value in volumes.items()}
    if db < 0:
        return {key: max(min(volumes[key], VOL_MIN), value) for key, value in new.items()}
    return {key: min(VOL_MAX, max(volumes[key], value)) for key, value in new.items()}


def want_pans(rom, start, rows, wanted):
    for row in rows:
        pans = [(start + token.args_off, token.args[0]) for _, token in play(rom, start) if token.cmd == PAN]
        assert pans, "%s: the track has no PAN command" % row.label
        for at, value in pans:
            wanted[at, "PAN"].setdefault(127 - value, row.label)


# Key rows: a KEYSH and a TUNE in front of each VOICE; patterns and repeats stay as they are

def parse_track(rom, song, index):
    """The commands of a track, in the order they stand in."""
    header = song_header(rom, song)
    starts = [u32(rom, header + 8 + 4 * i) - ROM_BASE for i in range(rom[header])]
    start = starts[index]
    end = min(offset for offset in [*starts, header] if offset > start)
    assert end - start < LONGEST_TRACK, "can't tell where this track ends; use KEYSH and TUNE rows"
    return read_tokens(rom, start, end)


def read_tokens(rom, start, end):
    tokens, status, position = [], None, start
    while position < end:
        # some tracks have padding before the next 4-aligned block
        if tokens and tokens[-1].cmd in (FINE, GOTO) and end - position < 4 and max(rom[position:end]) < 0x80:
            break
        token, position = read_token(rom, start, position, status)
        if token.cmd >= VOICE:
            status = token.cmd
        tokens.append(token)
    assert position <= end, "track does not end on a command boundary"
    return tokens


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
        token = tokens[i]
        entry[i].add((voice, keysh, tune))
        jump = index[token.target - start_addr] if token.target is not None else None
        if token.cmd == VOICE:
            work.append((i + 1, token.args[0], keysh, tune, stack))
        elif token.cmd == KEYSH:
            work.append((i + 1, voice, signed(token.args[0]), tune, stack))
        elif token.cmd == TUNE:
            work.append((i + 1, voice, keysh, token.args[0], stack))
        elif token.cmd == GOTO:
            work.append((jump, voice, keysh, tune, stack))
        elif token.cmd == PATT:
            work.append((jump, voice, keysh, tune, stack + (i + 1,)))
        elif token.cmd == PEND:
            work.append((stack[-1], voice, keysh, tune, stack[:-1]) if stack else (i + 1, voice, keysh, tune, stack))
        elif token.cmd == REPT:
            work += [(i + 1, voice, keysh, tune, stack), (jump, voice, keysh, tune, stack)]
        elif token.cmd != FINE:
            work.append((i + 1, voice, keysh, tune, stack))
    return entry


def shift_voices(tokens, start, shifts):
    """A track's commands with the shifts applied (voice -> semitones, tune steps), or None if nothing changes."""
    entry = reachable_states(tokens, start + ROM_BASE)
    shift_keys = any(k for k, _ in shifts.values())
    shift_tune = any(t for _, t in shifts.values())

    def semitones(voice):
        return shifts.get(voice, (0, 0))[0]

    def steps(voice):
        return shifts.get(voice, (0, 0))[1]

    def commands_for(voice_after, states, off):
        """KEYSH/TUNE that turn the track's current value (original plus the old voice's shift) into the new voice's."""
        out, message = [], "voice %d starts with more than one %s, so music-keys.tsv can't shift it; add %s rows to music-commands.tsv"
        if shift_keys and any(semitones(v) != semitones(voice_after) for v, _, _ in states):
            current = {k for _, k, _ in states}
            assert len(current) == 1, message % (voice_after, "KEYSH", "KEYSH")
            out.append(Token(off, KEYSH, False, [(current.pop() + semitones(voice_after)) & 0xFF]))
        if shift_tune and any(steps(v) != steps(voice_after) for v, _, _ in states):
            current = {t for _, _, t in states}
            assert len(current) == 1, message % (voice_after, "TUNE", "TUNE")
            value = current.pop() + steps(voice_after)
            assert 0 <= value <= 127, "TUNE out of range"
            out.append(Token(off, TUNE, False, [value]))
        return out

    # the engine starts a track on voice 0 with no shift applied yet (voice None stands for "no shift")
    out = commands_for(0, {(None, 0, TUNE_CENTER)}, PREFIX)
    changed = bool(out)
    for i, token in enumerate(tokens):
        states = entry.get(i, set())
        if token.cmd == VOICE:
            add = commands_for(token.args[0], states, BEFORE_VOICE)
            if add:
                token.implicit, changed = False, True
            out += add
        elif token.cmd in (KEYSH, TUNE) and states and (shift_keys if token.cmd == KEYSH else shift_tune):
            moves = {(semitones if token.cmd == KEYSH else steps)(v) for v, _, _ in states}
            assert len(moves) == 1, "shift differs between paths at +%#x" % token.off
            if moves != {0}:
                value = (signed(token.args[0]) if token.cmd == KEYSH else token.args[0]) + moves.pop()
                assert (-128 if token.cmd == KEYSH else 0) <= value <= 127, "shifted command out of range"
                token = Token(token.off, token.cmd, token.implicit, [value & 0xFF], token.target)
                changed = True
        out.append(token)
    return out if changed else None


def encode(tokens, new_start, old_start):
    """Bytes of a command list placed at file offset `new_start`; jumps land on the command they used to."""

    def encoded_size(token):
        address = 0 if token.target is None else 4
        return (0 if token.implicit else 1) + len(token.args) + address

    where, position, block = {}, 0, None
    for token in tokens:
        if token.off == BEFORE_VOICE and block is None:
            block = position
        if token.off >= 0:
            where[token.off], block = (position if block is None else block), None
        position += encoded_size(token)
    data = bytearray()
    for token in tokens:
        if not token.implicit:
            data.append(token.cmd)
        data += bytes(token.args)
        if token.target is not None:
            data += struct.pack("<I", ROM_BASE + new_start + where[token.target - ROM_BASE - old_start])
    return bytes(data)


def check_shifts(rom, start, new_data, new_start, rows):
    """The edited track must play the old track's commands, each note moved by its voice's shift."""
    def played(data, at):
        return [event for event in simulate(data, at, two_passes(rom, start)) if event.cmd not in (KEYSH, TUNE)]

    shifts = {row.voice: (row.semitones, row.steps) for row in rows}
    old, new = played(rom, start), played(new_data, new_start)
    assert [e[:4] for e in old] == [e[:4] for e in new], "edited track plays different commands"
    voices = {event.voice for event in old if event.cmd >= TIE}
    for row in rows:
        assert row.voice in voices, "%s: the voice plays no note" % row.label
    for a, b in zip(old, new):
        assert (b.keysh - a.keysh, b.tune - a.tune) == shifts.get(a.voice, (0, 0)), "tick %d: wrong shift" % a.tick


def tune_track(tokens, row):
    """Every TUNE gets the row's steps, and the track starts with one for the notes before its first."""
    for token in tokens:
        if token.cmd == TUNE:
            token.args = [token.args[0] + row.steps]
            assert 0 <= token.args[0] <= 127, "%s: a TUNE becomes %d; it goes from 0 to 127" % (row.label, token.args[0])
    return [Token(PREFIX, TUNE, False, [TUNE_CENTER + row.steps]), *tokens]


def check_tune(old, old_start, new, new_start, row):
    """The same commands at the same ticks, in both passes of the loop, and every note moved by the row's steps."""
    def played(data, start, steps):
        return [event._replace(tune=event.tune + steps) for event in simulate(data, start, two_passes(old, old_start)) if event.cmd != TUNE]

    assert played(old, old_start, row.steps) == played(new, new_start, 0), "%s: the tuned track plays something else" % row.label


# Command rows: the track is written out without patterns and repeats, so each command has one tick of its own

def write_out(data, start):
    """A track as (tick, command) pairs up to its GOTO or FINE, with a LOOP mark where the GOTO lands."""
    commands, places = [], {}
    for tick, token in play(data, start):
        places.setdefault(ROM_BASE + start + token.off, (len(commands), tick))
        if token.cmd >= FINE and token.cmd not in (PATT, PEND, REPT):
            commands.append((tick, token))
    if token.cmd == GOTO:
        index, tick = places[token.target]
        commands.insert(index, (tick, Token(0, LOOP, False)))
    return commands


def wait_bytes(ticks):
    out = bytearray()
    while ticks:
        step = max(clock for clock in CLOCKS if clock <= ticks)
        out.append(WAIT + CLOCKS.index(step))
        ticks -= step
    return out


def assemble(commands, new_start):
    """Bytes for `new_start` of a track written out as (tick, command) pairs."""
    out, now, loop = bytearray(), 0, None
    for tick, command in commands:
        out += wait_bytes(tick - now)
        now = tick
        if command.cmd == LOOP:
            loop = len(out)
            continue
        out += bytes([command.cmd, *command.args])
        if command.cmd == GOTO:
            out += struct.pack("<I", ROM_BASE + new_start + loop)
    return bytes(out)


def insert(commands, tick, cmd, value):
    """Put a command into a written-out track, in front of the tick's notes, which then start with the new value."""
    index = next(i for i, (t, c) in enumerate(commands) if t > tick or t == tick and c.cmd >= EOT)
    commands.insert(index, (tick, Token(0, cmd, False, [value & 0xFF])))


def insert_steps(commands, cmd, values):
    """Insert (tick, value) pairs, leaving out repeated values."""
    last = None
    for tick, value in values:
        if value != last:
            insert(commands, tick, cmd, value)
        last = value


def spelled_out(commands):
    """The commands with a key and a velocity on every note, so that a new note in front of one changes nothing."""
    key, velocity, out = 60, 127, []
    for tick, command in commands:
        if command.cmd == EOT:
            key = command.args[0] if command.args else key
            command = Token(0, EOT, False, [key])
        elif command.cmd >= TIE:
            args = command.args + [key, velocity][len(command.args):]
            key, velocity = args[:2]
            command = Token(0, command.cmd, False, args)
        out.append((tick, command))
    return out


def add_notes(commands, notes, loops):
    """The track jumps back later if a row says so, and the new notes play next to its own."""
    commands = spelled_out(commands)
    for row in loops:
        tick, jump = commands[-1]
        assert (tick, jump.cmd) == (row.first, GOTO), "%s: the track ends or jumps back at tick %d" % (row.label, tick)
        commands[-1] = row.last, jump
    for row in notes:
        assert row.last < commands[-1][0], "%s: the track ends at tick %d" % (row.label, commands[-1][0])
        index = next(i for i, (tick, _) in enumerate(commands) if tick > row.first)
        commands.insert(index, (row.first, Token(0, TIE + CLOCKS.index(row.length), False, [row.key, row.velocity])))
    return commands


def check_notes(old, old_start, new, new_start, notes, loops):
    """Next to the new notes the track must play what it played before, in the loop too, and jump back to the same place."""
    loop, end = loop_ticks(old, old_start)
    new_end = loops[0].last if loops else end
    assert loop_ticks(new, new_start) == (loop, new_end), "the track with added notes loops differently"

    def played(data, start, end):
        """The commands of two passes; the second one's ticks count from its start."""
        for event in simulate(data, start, two_passes(data, start)):
            values = event.args
            if event.cmd >= TIE:
                values = event.key, event.velocity, *event.args[2:]
            elif event.cmd == EOT:
                values = (event.key,)
            second_pass = end is not None and event.tick >= end
            yield second_pass, event.tick - (end if second_pass else 0), event.cmd, values

    expected = list(played(old, old_start, end))
    for row in notes:
        note = TIE + CLOCKS.index(row.length), (row.key, row.velocity)
        expected.append((False, row.first, *note))
        if end is not None and row.first >= loop:
            expected.append((True, row.first - loop, *note))
    assert sorted(played(new, new_start, new_end)) == sorted(expected), "the track with added notes plays something else differently"


def start_earlier(commands, row):
    """The notes of the row's ticks, each with its release, at their new places."""
    out, held = [], set()
    for tick, command in spelled_out(commands):
        moves = command.cmd >= TIE and row.covers(tick) or command.cmd == EOT and command.args[0] in held
        if command.cmd == TIE and moves:
            held.add(command.args[0])
        elif command.cmd == EOT:
            held.discard(command.args[0])
        out.append((tick - row.ticks * moves, command))
    return sorted(out, key=lambda pair: pair[0])


def check_earlier(old, old_start, new, new_start, row):
    """Each note has to sound as it did, only earlier, and nothing else may move."""
    def others(data, start):
        return [event[:3] for event in simulate(data, start, two_passes(old, old_start)) if event.cmd < EOT]

    loop, end = loop_ticks(old, old_start)
    assert loop_ticks(new, new_start) == (loop, end), "%s: the track loops differently" % row.label
    changes = {event.tick for event in simulate(old, old_start) if event.cmd < EOT}
    assert others(old, old_start) == others(new, new_start), "%s: the track plays something else" % row.label
    before, after = sounding(old, old_start), sounding(new, new_start)
    moved = {(tick - row.ticks * row.covers(tick), key): note for (tick, key), note in before.items()}
    assert len(moved) == len(before) and moved == after, "%s: a note gets another voice, key or length" % row.label
    assert any(row.covers(tick) for tick, _ in before), "%s: no note starts there" % row.label
    for (tick, _), (*_, length) in before.items():
        if row.covers(tick):
            assert length is not None, "%s: a note is held over the jump back" % row.label
            assert not changes & set(range(tick - row.ticks + 1, tick + 1)), "%s: a note would start before its commands" % row.label
    assert loop is None or not any(tick - row.ticks < loop <= tick for tick, _ in before if row.covers(tick)), (
        "%s: a note would leave the loop" % row.label)


def split_ticks(commands):
    """Every tick becomes two at twice the tempo, so that what moves tick by tick moves in smaller steps."""
    out, releases = [], []
    for tick, command in spelled_out(commands):
        cmd, args = command.cmd, command.args
        if cmd in (TEMPO, LFODL):
            args = [2 * args[0]]
        elif cmd == LFOS:
            args = [args[0] // 2]
        elif cmd > TIE:
            length = 2 * (CLOCKS[cmd - TIE] + sum(args[2:]))
            step = max(clock for clock in CLOCKS if clock <= length)
            cmd, args = TIE + CLOCKS.index(step), args[:2] + [length - step] * (step < length)
            if length - step > 3:  # too long for a note command: a tie that ends there
                cmd, args = TIE, args[:2]
                releases.append((2 * tick + length, args[0]))
        assert max(args, default=0) <= 255, "tick %d: the tempo or the vibrato's delay is too high to double" % tick
        out.append((2 * tick, Token(0, cmd, False, args)))
    for tick, key in releases:
        index = next((i for i, (t, _) in enumerate(out) if t >= tick), None)
        if index is not None:
            out.insert(index, (tick, Token(0, EOT, False, [key])))
    return out


def sounding(data, start):
    """{(tick, key): (what a note plays with, its length)} of a track's notes; the length is None if it is still held at the end."""
    notes, held = {}, {}
    for event in simulate(data, start):
        place = event.tick, event.key
        if event.cmd == EOT:
            first = held.pop(event.key, None)
            if first is not None:
                notes[first, event.key] = *notes[first, event.key][:-1], event.tick - first
        elif event.cmd >= TIE:
            assert event.key not in held, "two notes of the key %d overlap at tick %d" % (event.key, event.tick)
            length = None if event.cmd == TIE else CLOCKS[event.cmd - TIE] + sum(event.args[2:])
            notes[place] = event.keysh, event.velocity, event.voice, event.tune, length
            if event.cmd == TIE:
                held[event.key] = event.tick
    return notes


def check_split_ticks(old, old_start, new, new_start):
    """The same notes must sound for the same time, two ticks for each one, and nothing else may move.

    Returns {tick: length} of the notes that go on after the track's end, for check_held_over()."""
    def others(data, start, factor):
        return [(event.tick * factor, event.cmd, event.args) for event in simulate(data, start)
                if event.cmd < EOT and event.cmd not in (TEMPO, LFOS, LFODL)]

    loop, end = loop_ticks(old, old_start)
    assert loop_ticks(new, new_start) == ((None, None) if end is None else (2 * loop, 2 * end)), "the split track loops differently"
    assert others(old, old_start, 2) == others(new, new_start, 1), "the split track plays something else"
    before, after, held_over = sounding(old, old_start), sounding(new, new_start), {}
    assert [(2 * tick, key) for tick, key in before] == list(after), "the split track has other notes"
    for (tick, key), (*values, length) in before.items():
        *new_values, new_length = after[2 * tick, key]
        if length and new_length is None:
            held_over[2 * tick] = 2 * length
            new_length = 2 * length
        assert (new_values, new_length) == (values, length and 2 * length), "the split track changes the note at tick %d" % tick
    return held_over


def check_held_over(data, start, held_over):
    """A tie that goes on after the jump back ends with the release that the loop has for its key, which has to be in the right place."""
    held = {}
    for event in simulate(data, start, two_passes(data, start)):
        if event.cmd == EOT and event.key in held:
            tick = held.pop(event.key)
            assert event.tick == tick + held_over[tick], "the note at tick %d goes on after the track's end; make it end there" % (tick // 2)
        elif event.cmd == TIE and event.tick in held_over:
            held[event.key] = event.tick
    assert not held, "the note at tick %d never ends" % (min(held.values()) // 2)


def split_row(row):
    """A command row in the ticks that split_ticks() leaves."""
    row = replace(row, first=2 * row.first, last=2 * row.last)
    return replace(row, delay=2 * row.delay, length=2 * row.length) if row.kind == "SLIDE" else row


def tune_notes(commands, rows):
    """A TUNE in front of each note that needs another one than the track has; `rows` are the PITCH rows."""
    out, voice, keysh, key, base, extra = [], 0, 0, 60, TUNE_CENTER, 0
    for tick, command in commands:
        if command.cmd == VOICE:
            voice = command.args[0]
        elif command.cmd == KEYSH:
            keysh = signed(command.args[0])
        elif command.cmd == TUNE:
            base = command.args[0]
            command = Token(0, TUNE, False, [base + (extra or 0)])
        elif command.cmd == LOOP:
            extra = None  # the track comes back here with the last note's tuning
        elif command.cmd >= EOT and command.args:
            key = command.args[0]
        if command.cmd >= TIE:
            wanted = sum(row.steps(key + keysh) for row in rows if row.voice == voice and row.covers(tick))
            if wanted != extra:
                assert 0 <= base + wanted <= 127, "tick %d: a TUNE becomes %d; it goes from 0 to 127" % (tick, base + wanted)
                out.append((tick, Token(0, TUNE, False, [base + wanted])))
                extra = wanted
        out.append((tick, command))
    return out


def check_tuned_notes(old, old_start, new, new_start, rows):
    """Nothing but the tuning may change, each note of the rows' voices has to get its own, and keep it while it sounds."""
    def played(data, start):
        return [event for event in simulate(data, start, two_passes(old, old_start)) if event.cmd != TUNE]

    before, after = played(old, old_start), played(new, new_start)
    assert [event._replace(tune=0) for event in before] == [event._replace(tune=0) for event in after], "the tuned track plays something else"
    loop, end = loop_ticks(old, old_start)
    unused, moved = {row.label for row in rows}, {}
    for a, b in zip(before, after):
        if a.cmd >= TIE:
            tick = a.tick if end is None or a.tick < end else a.tick - end + loop
            applied = [row for row in rows if row.voice == a.voice and row.covers(tick)]
            unused -= {row.label for row in applied}
            moved[tick] = b.tune - a.tune
            assert moved[tick] == sum(row.steps(a.key + a.keysh) for row in applied), "tick %d: wrong tuning" % a.tick
    assert not unused, "%s: no note there to tune" % min(unused, default="")
    for (first, _), (*_, length) in sounding(new, new_start).items():
        bent = [tick for tick, steps in moved.items() if length and first < tick < first + length and steps != moved[first]]
        assert not bent, "the note at tick %d still sounds when the one at tick %d is tuned" % (first, bent[0])


def shorten_loop(commands, row):
    """The track jumps back to the row's last tick, behind what should play only once."""
    first = next((tick for tick, command in commands if command.cmd == LOOP), None)
    assert first is not None, "%s: the track has no loop" % row.label
    assert (first, commands[-1][1].cmd) == (row.first, GOTO), "%s: the track's loop starts at tick %d" % (row.label, first)
    assert row.last < commands[-1][0], "%s: the track jumps back at tick %d" % (row.label, commands[-1][0])
    # a tie that ends right where the loop starts belongs to the notes before it
    before = [(tick, command) for tick, command in commands
              if command.cmd != LOOP and (tick < row.last or tick == row.last and command.cmd == EOT)]
    after = [(tick, command) for tick, command in commands
             if command.cmd != LOOP and (tick > row.last or tick == row.last and command.cmd != EOT)]
    return [*before, (row.last, Token(0, LOOP, False)), *after]


def repeat_end(commands, row):
    """The track plays the row's ticks over and over instead of ending, or instead of a longer loop."""
    end, last = commands[-1]
    assert last.cmd == FINE or row.last < end, "%s: the track loops at tick %d already; a LOOP row can make that later" % (row.label, end)
    assert row.first < end, "%s: the track ends at tick %d, before the loop" % (row.label, end)
    # after the jump back the loop's first note comes after another one than before, so it can't leave anything out
    played = [(tick, command) for tick, command in spelled_out(commands[:-1]) if command.cmd != LOOP]
    commands = [*played, (LAST_TICK, Token(0, GOTO, False))]
    for tick, command in commands:
        if command.cmd >= TIE:
            assert release_tick(commands, tick) <= row.last, "%s: the note at tick %d goes on after the loop's end" % (row.label, tick)
    # what comes after the last note changes nothing that is heard
    commands = [(tick, command) for tick, command in commands if tick < row.last or tick == row.last and command.cmd == EOT]
    index = next(i for i, (tick, _) in enumerate(commands) if tick >= row.first)
    commands.insert(index, (row.first, Token(0, LOOP, False)))
    return [*commands, (row.last, Token(0, GOTO, False))]


def check_new_loop(old, old_start, new, new_start, row, loop, end):
    """The first pass must play as before, and every note must play the same after the jump back."""
    assert loop_ticks(new, new_start) == (loop, end), "%s: the loop is not where it should be" % row.label
    names = {cmd: name for name, cmd in CURVE_COMMANDS.items()}

    def notes(data, start, last):
        """(tick, note, every setting the track has made by then) up to the tick `last`, where only a tie may still end"""
        settings = {}
        for event in simulate(data, start, last + 1):
            if event.cmd < EOT:
                settings[event.cmd] = event.args
            elif event.cmd == EOT:
                yield event.tick, (event.cmd, event.key), {}
            elif event.tick < last:
                yield event.tick, (event.cmd, event.key, event.velocity), dict(settings)

    first_pass = list(notes(old, old_start, end))
    played = list(notes(new, new_start, 2 * end - loop))
    again = [(tick + end - loop, note, settings) for tick, note, settings in first_pass
             if tick > loop or tick == loop and note[0] != EOT]
    for (tick, _, before), (_, _, after) in zip(again, played[len(first_pass):]):
        for cmd in before.keys() | after.keys():
            assert before.get(cmd) == after.get(cmd), (
                "%s: the note at tick %d starts with another %s after the jump back; add a row for it at tick %d"
                % (row.label, tick - end + loop, names.get(cmd, "command %#x" % cmd), loop))
    assert played == first_pass + again, "%s: the notes after the jump back play differently" % row.label


def add_curves(commands, curves):
    """The curves take the place of the track's own commands of their kind in their ticks."""
    commands = [(t, c) for t, c in commands if not any(c.cmd == curve.cmd and curve.covers(t) for curve in curves)]
    for curve in curves:
        assert curve.last < commands[-1][0], "%s: the track ends at tick %d" % (curve.label, commands[-1][0])
        insert_steps(commands, curve.cmd, [(tick, curve.value(tick)) for tick in range(curve.first, curve.last + 1)])
    return commands


def release_tick(commands, first):
    """The tick where the note that starts at `first` is released."""
    note = next(c for t, c in commands if t == first and c.cmd >= TIE)
    if note.cmd == TIE:
        return next((t for t, c in commands if t > first and c.cmd == EOT), commands[-1][0])
    return first + CLOCKS[note.cmd - TIE] + sum(note.args[2:])


def add_slides(commands, slides, curves):
    """Bend the slides' notes; the note after one starts on its key again unless the track bends that note itself."""
    notes = sorted({t for t, c in commands if c.cmd >= TIE})
    next_note = dict(zip(notes, notes[1:] + [commands[-1][0] - 1]))
    spans = {}
    for slide in slides:
        bent_notes = [t for t in notes if slide.covers(t)]
        assert bent_notes, "%s: no note starts there" % slide.label
        spans.update({t: (next_note[t], slide) for t in bent_notes})
    commands = [(t, c) for t, c in commands if c.cmd != BEND or not any(a <= t < b for a, (b, _) in spans.items())]
    own_bends = {t for t, c in commands if c.cmd == BEND}
    ranges = [(0, ENGINE_START[BENDR], "the track itself")]
    for t, c in commands:
        if c.cmd == BENDR:
            ranges.append((t, c.args[0], next((row.label for row in of_kind(curves, "BENDR") if row.covers(t)), "the track itself")))
    for first, (end, slide) in spans.items():
        for curve in of_kind(curves, "BEND"):
            assert curve.last < first or curve.first >= end, "%s bends the note of %s" % (curve.label, slide.label)
        reach = [value for t, value, _ in ranges if t <= first][-1]
        fits = -reach <= min(slide.start, slide.end) and max(slide.start, slide.end) < reach
        assert fits, "%s: BENDR is %d at tick %d, too small for it" % (slide.label, reach, first)
        release = release_tick(commands, first)
        for tick, value, source in ranges:
            assert value == reach or not first < tick < release, (
                "%s changes BENDR at tick %d, inside a note of %s" % (source, tick, slide.label))
        bends = [(tick, BEND_CENTER + round(slide.semitones(tick - first) * 64 / reach)) for tick in range(first, end)]
        insert_steps(commands, BEND, bends)
        if end not in spans and end not in own_bends:
            insert(commands, end, BEND, BEND_CENTER)
    return commands


def check_added(old, old_start, new, new_start, rows):
    """Commands of other kinds must play as before, and a note must start with the same values every time the track loops."""
    kinds = {row.cmd for row in rows}

    def others(data, start):
        return [event[:3] for event in simulate(data, start, two_passes(data, start)) if event.cmd not in kinds]

    loop, end = loop_ticks(new, new_start)
    assert loop_ticks(old, old_start) == (loop, end), "the track with added commands loops differently"
    assert others(old, old_start) == others(new, new_start), "the track with added commands plays something else differently"
    if end is None:
        return
    watched = kinds.union(*(DEPENDS_ON.get(kind, ()) for kind in kinds))
    values, heard = {kind: ENGINE_START.get(kind) for kind in watched}, {}
    for event in simulate(new, new_start, two_passes(new, new_start)):
        if event.cmd in watched:
            values[event.cmd] = event.args[0]
        elif event.cmd >= TIE and event.tick < end:
            heard[event.tick] = dict(values)
        elif event.cmd >= TIE:
            tick = event.tick - (end - loop)
            for name, kind in CURVE_COMMANDS.items():
                involved = [row for row in rows if kind in {row.cmd, *DEPENDS_ON.get(row.cmd, ())}]
                assert not involved or values[kind] == heard[tick][kind], (
                    "%s: the note at tick %d starts with %s %d the first time and %d after the loop; add a %s row at tick %d"
                    % (max(involved, key=lambda row: row.last).label, tick, name, heard[tick][kind], values[kind], name, loop))


# Putting it together

def check_voices_heard(data, start, voices):
    """A VOICE row does nothing if the track sets its own voice again before the next note."""
    loop, end = loop_ticks(data, start)
    unheard, current = {row.label for row in voices}, None
    for event in simulate(data, start, two_passes(data, start)):
        if event.cmd == VOICE:
            tick = event.tick - (end - loop) if end is not None and event.tick >= end else event.tick
            current = next((row.label for row in voices if row.covers(tick)), None)
        elif event.cmd >= TIE:
            unheard.discard(current)
    assert not unheard, "%s: no note plays with it, the track sets its voice again first" % min(unheard)


def check_vibrato_set(data, start):
    """The engine's own vibrato speed, which a track has before its first LFOS, would be twice as fast with split ticks."""
    for event in simulate(data, start):
        if event.cmd == LFOS:
            return
        assert event.cmd != MOD or not event.args[0], "tick %d: a track with split ticks needs an LFOS before its MOD" % event.tick


def check_loops(rom, tracks, plan):
    """The tracks of a song go round together, so a later loop has to be the same for all of them."""
    loops = defaultdict(dict)  # (song, LOOP or RETURN) -> {track: its row}
    for (song, track), rows in sorted(plan.items()):
        for row in of_kind(rows, "LOOP", "RETURN"):
            loops[song, row.kind][track] = row
    for (song, _), changed in loops.items():
        example = next(iter(changed.values()))
        for track in [track for other, track in tracks if other == song]:
            row = changed.get(track)
            assert row or loop_ticks(rom, tracks[song, track])[1] is None, (
                "%s: track %d has no such row and would drift away" % (example.label, track))
            same_length = row is None or row.last - row.first == example.last - example.first
            assert same_length, "%s: the loop changes by another length than in the song's other tracks" % row.label


def check_repeats(rom, tracks, plan):
    """A song that ended gets the same loop in all tracks; those that are over before it may still end."""
    repeats = {place: row for place, rows in sorted(plan.items()) for row in of_kind(rows, "REPEAT")}
    for (song, _), example in repeats.items():
        for track in [track for other, track in tracks if other == song]:
            row = repeats.get((song, track))
            if row:
                same = (row.first, row.last) == (example.first, example.last)
                assert same, "%s: the song's other tracks have another loop" % row.label
            else:
                *_, (end, last) = play(rom, tracks[song, track])
                over = last.cmd == FINE and end <= example.first
                assert over, "%s: track %d has no such row, but it plays in the loop" % (example.label, track)


def move_track(rom, song, index, start, rows, cursor):
    """The bytes for the free ROM at `cursor` of a track with its key and command rows applied; `rom` has its other changes."""
    keys, slides, notes, loops, returns, repeats, pitches = (
        of_kind(rows, kind) for kind in ("KEY", "SLIDE", "NOTE", "LOOP", "RETURN", "REPEAT", "PITCH"))
    curves = [row for row in rows if isinstance(row, Curve)]
    split = of_kind(rows, "ticks")
    data = b""
    if keys:
        try:
            tokens = parse_track(rom, song, index)
        except AssertionError as err:
            raise AssertionError("%s: %s" % (keys[0].label, err))
        tokens = shift_voices(tokens, start, {row.voice: (row.semitones, row.steps) for row in keys})
        assert tokens is not None, "%s: the track's key rows change nothing" % keys[0].label
        data = encode(tokens, cursor, start)
        shifted = rom[:cursor] + data
        check_shifts(rom, start, shifted, cursor, keys)
        rom, start = shifted, cursor
    if notes or loops:
        data = assemble(add_notes(write_out(rom, start), notes, loops), cursor)
        longer = rom[:cursor] + data
        check_notes(rom, start, longer, cursor, notes, loops)
        rom, start = longer, cursor
    for row in of_kind(rows, "EARLIER"):
        data = assemble(start_earlier(write_out(rom, start), row), cursor)
        check_earlier(rom, start, rom[:cursor] + data, cursor, row)
        rom, start = rom[:cursor] + data, cursor
    if split:
        data = assemble(split_ticks(write_out(rom, start)), cursor)
        held_over = check_split_ticks(rom, start, rom[:cursor] + data, cursor)
        rom, start = rom[:cursor] + data, cursor
        curves, slides, returns, repeats, pitches = (
            list(map(split_row, changed)) for changed in (curves, slides, returns, repeats, pitches))
    if curves or slides:
        data = assemble(add_slides(add_curves(write_out(rom, start), curves), slides, curves), cursor)
        check_added(rom, start, rom[:cursor] + data, cursor, curves + slides)
        rom, start = rom[:cursor] + data, cursor
        check_voices_heard(rom, start, of_kind(curves, "VOICE"))
    for row in returns:
        _, end = loop_ticks(rom, start)
        data = assemble(shorten_loop(write_out(rom, start), row), cursor)
        check_new_loop(rom, start, rom[:cursor] + data, cursor, row, row.last, end)
        rom, start = rom[:cursor] + data, cursor
    for row in repeats:
        data = assemble(repeat_end(write_out(rom, start), row), cursor)
        check_new_loop(rom, start, rom[:cursor] + data, cursor, row, row.first, row.last)
        rom, start = rom[:cursor] + data, cursor
    if pitches:
        data = assemble(tune_notes(write_out(rom, start), pitches), cursor)
        check_tuned_notes(rom, start, rom[:cursor] + data, cursor, pitches)
        rom, start = rom[:cursor] + data, cursor
    if split:
        check_vibrato_set(rom, start)
        check_held_over(rom, start, held_over)
    for row in of_kind(rows, "tune"):
        if not data:
            try:
                tokens = parse_track(rom, song, index)
            except AssertionError:  # its end is not in sight, so it moves without its patterns
                data = assemble(write_out(rom, start), cursor)
                rom, start = rom[:cursor] + data, cursor
        if data:
            tokens = read_tokens(rom, start, start + len(data))
        data = encode(tune_track(tokens, row), cursor, start)
        check_tune(rom, start, rom[:cursor] + data, cursor, row)
    return data + b"\xFF" * (-len(data) % 4)


def summary(rows):
    """What changed in a moved track, for its comment in the asm."""
    voices = ["voice %d %+d st %+d/64" % (row.voice, row.semitones, row.steps) for row in of_kind(rows, "KEY")]
    return ", ".join(sorted(voices) + sorted({row.kind for row in rows} - {"KEY"}))


def main():
    rom = Path(sys.argv[1] if len(sys.argv) > 1 else REPO / "bin" / "m12fresh.gba").read_bytes()
    assert set(rom[FREE_BASE:FREE_END]) == {0xFF}, "the block for moved tracks is not empty"
    rom = with_restored_parts(rom)
    tracks = all_tracks(rom)
    plan, reverbs = read_tables(tracks)
    try:
        check_loops(rom, tracks, plan)
        check_repeats(rom, tracks, plan)
    except AssertionError as err:
        sys.exit("%s; nothing written" % err)
    lines, moved, failed = [], bytearray(), 0
    for (song, index), rows in sorted(plan.items()):
        name, start = "song %d track %d" % (song, index), tracks[song, index]
        try:
            check_overlaps(rows)
            changes = changes_in_place(rom, start, rows)
            image = bytearray(rom)
            for (offset, _), value in changes.items():
                image[offset] = value
            if any(row.kind in MOVING_KINDS for row in rows):
                start = FREE_BASE + len(moved)
                data = move_track(image, song, index, tracks[song, index], rows, start)
                image[start:start + len(data)] = data
                moved += data
                pointer = song_header(rom, song) + 8 + 4 * index
                lines += ["//%s: %s (%d bytes)" % (name, summary(rows), len(data)),
                          ".org %#x :: dw %#x" % (ROM_BASE + pointer, ROM_BASE + start)]
            else:
                for (offset, what), value in sorted(changes.items()):
                    change = "%s %d -> %d" % (what, rom[offset], value)
                    lines.append(".org %#x :: .byte %d //%s: %s" % (ROM_BASE + offset, value, name, change))
            check_key_range(image, start, rows)
        except AssertionError as err:
            print("%s: %s" % (name, err))
            failed += 1
    if failed:
        sys.exit("%d of %d tracks failed; nothing written" % (failed, len(plan)))
    left = FREE_END - FREE_BASE - len(moved)
    if left < 0:
        sys.exit("the moved tracks are %d bytes too long for their block; nothing written" % -left)
    for song, reverb in sorted(reverbs.items()):
        at = song_header(rom, song) + 3
        change = "reverb %d -> %d" % (rom[at] & 0x7F, reverb)
        lines.append(".org %#x :: .byte %#x //song %d: %s" % (ROM_BASE + at, 0x80 | reverb, song, change))
    head = ["//Generated by tools/make-music-tracks.py from the tables in tools/music-tables.md; change those, not this file.",
            "//Fixes for MOTHER 2's song tracks. The block holds the tracks that got longer and moved.",
            ".org %#x :: .incbin \"data/m2-music-tracks.bin\"" % (ROM_BASE + FREE_BASE)]
    (REPO / "src" / "data" / "m2-music-tracks.bin").write_bytes(moved)
    (REPO / "src" / "m2-music-tracks.asm").write_text("\n".join(head + lines) + "\n")
    print("%d tracks changed, %d bytes of moved tracks, %d left in the block" % (len(plan), len(moved), left))


if __name__ == "__main__":
    main()
