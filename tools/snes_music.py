"""MOTHER 2's songs as the SNES plays them: its sound program's notes, volumes and pitches, and its instruments.

The sound program is Nintendo's N-SPC. Shared by the make-music tools."""
import struct
from dataclasses import dataclass, field

from song_tracks import signed

DATASET, PACK_TABLE = 0x4CAA5, 0x4CCE2  # Japanese ROM: song-to-pack table, pack pointers
SONG_PTRS, INST_TABLE, DIR_TABLE = 0x2E48, 0x6E00, 0x6C00  # addresses in SPC RAM
SNES_RATE = 32000     # samples per second of the DSP
TICK_SECONDS = 0.512  # length of a tick at tempo 1

COMMAND_ARGS = [1, 1, 2, 3, 0, 1, 2, 1, 2, 1, 1, 3, 0, 1, 2, 3, 1, 3, 3, 0, 1, 3, 0, 3, 3, 3, 1, 2, 0, 0, 0]  # of 0xE0 to 0xFE
COMMAND_NAMES = {
    0xE0: "inst", 0xE1: "pan", 0xE2: "panfade", 0xE3: "vibrato", 0xE4: "vibrato_off", 0xE5: "mvol", 0xE6: "mvolfade",
    0xE9: "gtranspose", 0xEA: "ctranspose", 0xEB: "tremolo", 0xEC: "tremolo_off", 0xED: "vol", 0xEE: "volfade",
    0xEF: "call", 0xF1: "penv_to", 0xF2: "penv_from", 0xF3: "penv_off", 0xF4: "tune", 0xFA: "perc_base"}
GLIDE = 0xF9  # counts only right behind the note or tie that it bends
TIE, REST, FIRST_DRUM = 0xC8, 0xC9, 0xCA  # a channel's bytes from 0x80 to 0xDF are notes, those for drums name their instrument
DRUM_KEY = 0x24
FAST_FORWARD = (0x80, 0x81)  # words of the pattern list that switch it on and off; other small ones jump back

GATE = [0x32, 0x65, 0x7F, 0x98, 0xB2, 0xCB, 0xE5, 0xFC]
VELOCITY = [0x19, 0x32, 0x4C, 0x65, 0x72, 0x7F, 0x8C, 0x98, 0xA5, 0xB2, 0xBF, 0xCC, 0xD8, 0xE5, 0xF2, 0xFC]
PAN_VOLUME = [0, 1, 3, 7, 13, 21, 30, 41, 52, 66, 81, 94, 103, 110, 115, 119, 122, 124, 125, 126, 127]  # of one side, per pan step
PITCH_TABLE = [2143, 2270, 2405, 2548, 2700, 2860, 3030, 3211, 3402, 3604, 3818, 4045, 4286]
PITCH_LIMIT = 0x4000  # the DSP keeps 14 bits of a pitch
SEMITONE_VIBRATO = 0xF0  # over this, a vibrato's extent counts semitones instead of 1/256 of them


@dataclass
class Note:
    tick: int
    dur: int
    key: int        # note number after transposes, -1 for rests and ties
    kind: str       # note, tie or rest
    inst: int
    gate: int
    vel: int
    tune: int       # 1/256 semitones on top of the key
    volume: float   # channel volume 0-255 at the note start, fades included
    vib: tuple      # (delay, rate, extent) or None
    penv: tuple     # slide set for all notes: ("to" or "from", delay, length, semitones) or None
    glides: list = field(default_factory=list)  # slides of this note alone: (ticks after its start, length, note number it goes to)


# --- Reading a song -----------------------------------------------------------------------------------------------------

def u16(ram, a):
    return ram[a] | (ram[a + 1] << 8)


def read_snes_rom(path):
    rom = path.read_bytes()
    has_copier_header = len(rom) % 0x8000 == 0x200
    return rom[0x200:] if has_copier_header else rom


def load_snes_ram(rom, track):
    """SPC RAM once `track` has been requested: engine, sample packs and the sequence pack."""
    ram = bytearray(65536)
    packs = [rom[DATASET + 2]] + list(rom[DATASET + 3 * (track - 1):DATASET + 3 * track])
    for pack in packs:
        if pack == 0xFF:
            continue
        pos = ((rom[PACK_TABLE + 3 * pack] + 0xE2 - 0xC0) << 16) | u16(rom, PACK_TABLE + 3 * pack + 1)
        while (size := u16(rom, pos)) != 0:
            dest = u16(rom, pos + 2)
            ram[dest:dest + size] = rom[pos + 4:pos + 4 + size]
            pos += 4 + size
    return ram


def stream_length(ram, addr, dur):
    """Ticks a channel stream lasts up to its first top-level 0 byte; the shortest channel ends the pattern."""
    t, p, call = 0, addr, None
    while True:
        b = ram[p]
        p += 1
        if b == 0:
            if call is None:
                return t
            ret, left, sub = call
            call, p = ((ret, left - 1, sub), sub) if left > 1 else (None, ret)
        elif b < 0x80:
            dur = b
            p += ram[p] < 0x80
        elif b >= 0xE0:
            if b == 0xEF:
                sub = u16(ram, p)
                call, p = (p + 3, ram[p + 2], sub), sub
            else:
                p += COMMAND_ARGS[b - 0xE0]
        else:
            t += dur


def setting_at(events, tick, name, start, bits=0xFF):
    """A setting at `tick`, from its commands and its fades (duration, target), which begin at the value reached so far."""
    value, fade = start, None

    def reached(t):
        if fade is None:
            return value
        begin, length, origin, target = fade
        return origin + (target - origin) * min(1.0, (t - begin) / max(1, length))

    for t, event, args in events:
        if t > tick:
            break
        if event == name:
            value, fade = args[0] & bits, None
        elif event == name + "fade":
            fade = (t, args[0], reached(t), args[1] & bits)
    return reached(tick)


def volume_at(events, tick):
    return setting_at(events, tick, "vol", 255.0)


def pan_at(events, tick):
    """Pan from 0 to 20. The bits over it turn a side's wave upside down, which the GBA can't do."""
    return setting_at(events, tick, "pan", 10.0, bits=0x1F)


def decode_channels(ram, track, rounds=1):
    """(notes, events) of the eight channels for one walk through the pattern list, up to its loop jump, or for more rounds of the loop."""
    notes = [[] for _ in range(8)]
    events = [[] for _ in range(8)]
    state = [dict(inst=0, tune=0, gate=0, vel=0, dur=0, ctr=0, vib=None, penv=None) for _ in range(8)]
    glob = dict(gtr=0, perc=0)
    ptr, t0 = u16(ram, SONG_PTRS + 2 * track), 0
    while word := u16(ram, ptr):
        ptr += 2
        if word in FAST_FORWARD:
            continue
        if word < 0x100:
            rounds -= 1
            if rounds == 0:
                break
            ptr = u16(ram, ptr)
            continue
        starts = [u16(ram, word + 2 * c) for c in range(8)]
        length = min(stream_length(ram, a, state[c]["dur"]) for c, a in enumerate(starts) if a >= 0x100)
        for c, a in enumerate(starts):
            if a >= 0x100:
                run_stream(ram, a, t0, length, state[c], glob, notes[c], events[c])
        t0 += length
    return notes, events


def run_stream(ram, addr, t0, limit, st, glob, notes, events):
    """Adds what one channel plays in one pattern to `notes` and `events`."""
    t, p, call = 0, addr, None
    held = next((n for n in reversed(notes) if n.kind != "tie"), None)  # the note that a tie goes on with
    while t < limit:
        b = ram[p]
        p += 1
        if b == 0:
            if call is None:
                return
            ret, left, sub = call
            call, p = ((ret, left - 1, sub), sub) if left > 1 else (None, ret)
        elif b < 0x80:
            st["dur"] = b
            if ram[p] < 0x80:
                st["gate"], st["vel"] = (ram[p] >> 4) & 7, ram[p] & 15
                p += 1
        elif b >= 0xE0:
            args = list(ram[p:p + COMMAND_ARGS[b - 0xE0]])
            p += len(args)
            name = COMMAND_NAMES.get(b)
            if name == "inst":
                st["inst"] = args[0] if args[0] < 0x80 else args[0] - FIRST_DRUM + glob["perc"]
            elif name == "gtranspose":
                glob["gtr"] = signed(args[0])
            elif name == "ctranspose":
                st["ctr"] = signed(args[0])
            elif name == "tune":
                st["tune"] = args[0]
            elif name == "perc_base":
                glob["perc"] = args[0]
            elif name == "vibrato":
                st["vib"] = tuple(args)
            elif name == "vibrato_off":
                st["vib"] = None
            elif name in ("penv_to", "penv_from"):
                st["penv"] = (name[5:], *args)
            elif name == "penv_off":
                st["penv"] = None
            elif name == "call":
                sub = args[0] | (args[1] << 8)
                call, p = (p, args[2], sub), sub
                continue
            events.append((t0 + t, name, tuple(args)))
        else:
            dur = min(st["dur"], limit - t)
            kind = {REST: "rest", TIE: "tie"}.get(b, "note")
            transpose = glob["gtr"] + st["ctr"]
            if b >= FIRST_DRUM:
                inst, key = b - FIRST_DRUM + glob["perc"], DRUM_KEY + transpose
            else:
                inst, key = st["inst"], (b & 0x7F) + transpose if kind == "note" else -1
            penv = st["penv"]
            if penv:
                slide, *times, semitones = penv
                # the engine keeps 7 bits of the note it slides to, so a slide to below 0 climbs instead
                penv = (slide, *times, signed(semitones) + 128 * (slide == "to" and key + signed(semitones) < 0))
            note = Note(t0 + t, dur, key, kind, inst, st["gate"], st["vel"], st["tune"], volume_at(events, t0 + t), st["vib"], penv)
            notes.append(note)
            if kind != "tie":
                held = note
            if held and ram[p] == GLIDE:
                delay, length, goal = ram[p + 1:p + 4]
                held.glides.append((note.tick - held.tick + delay, length, (goal & 0x7F) + transpose))
                note.penv = None  # the glide takes the place of the slide that all notes have
            t += dur


def sounding_notes(notes, gap=2):
    """[(note, ticks it sounds)]: a tie extends the note before it, and the gate only cuts the last segment.

    The SNES lets go of a note at least 2 ticks (`gap`) before the next one."""
    out = []
    for n in notes:
        held = max(1, min(n.dur * GATE[n.gate] // 256, n.dur - gap))
        if n.kind == "tie" and out:
            note, _, full = out[-1]
            out[-1] = (note, full + held, full + n.dur)
        elif n.kind == "note":
            out.append((n, held, n.dur))
    return [(n, sound) for n, sound, _ in out]


class Course:
    """How loud a channel is, and on which side, tick by tick, under its held notes too."""

    def __init__(self, events, channel):
        self.channel = events[channel]
        # the master volume works like a channel's
        self.master = sorted((tick, name[1:], args) for channel in events for tick, name, args in channel if name in ("mvol", "mvolfade"))
        self.fades = [(tick, tick + args[0]) for tick, name, args in self.channel + self.master if name in ("volfade", "panfade")]

    def tremolo(self, note_tick, tick):
        """The share of the volume that the tremolo leaves at `tick`, or None while there is none. Each note starts its wave afresh."""
        setting = None
        for t, name, args in self.channel:
            if t <= tick and name in ("tremolo", "tremolo_off"):
                setting = args if name == "tremolo" else None
        if setting is None:
            return None
        delay, rate, extent = setting
        age = tick - note_tick - delay
        if age < 0:
            return None
        phase = (age + 1) * rate % 256
        return 1 - min(phase, 256 - phase) / 128 * extent / 256

    @staticmethod
    def audible(factors, pan):
        """Whether the engine's product reaches the DSP: it works in whole numbers, so its softest notes come out as 0."""
        volume, *others = map(int, factors)
        for factor in others:
            volume = volume * factor >> 8
        return any((volume * volume >> 8) * PAN_VOLUME[int(side)] >> 8 for side in (pan, 20 - pan))

    def under(self, note, sound):
        """(volumes, pans) in each tick of a note. The SNES engine multiplies its volumes and squares the product.

        It looks at a plain volume or pan command only when a note starts, or while a fade or tremolo runs."""
        volumes, pans = [], []
        for tick in range(note.tick, note.tick + sound):
            tremolo = self.tremolo(note.tick, tick)
            if tick == note.tick or tremolo is not None or any(start <= tick <= end for start, end in self.fades):
                swing, master = 255 * (1 if tremolo is None else tremolo), volume_at(self.master, tick)
                volume, pan = volume_at(self.channel, tick), pan_at(self.channel, tick)
                heard = self.audible([swing, master, VELOCITY[note.vel], volume], pan)
                level = (swing * master * volume / 255 ** 3) ** 2 if heard else 0.0
            volumes.append(level)
            pans.append(pan)
        return volumes, pans


# --- Pitches ------------------------------------------------------------------------------------------------------------

def dsp_pitch(note, mult):
    """The DSP pitch register the sound program writes for a note number (plus fraction) and instrument multiplier.

    From note 84 on it shifts the pitch until nothing is left, and a note under 0 wraps around to a number up there."""
    number = round(note * 256) & 0xFFFF
    hi = number >> 8
    # it plays high notes a little sharp and low ones a little flat, more with each one
    number += hi - 0x34 if hi >= 0x34 else 2 * (hi - 0x13) if hi < 0x13 else 0
    hi, lo = (number >> 8) & 0xFF, number & 0xFF
    octave, semi = divmod(hi, 12)
    if octave > 6:
        return 0
    a, b = PITCH_TABLE[semi], PITCH_TABLE[semi + 1]
    pitch = a + ((lo * (b - a)) >> 8)
    return ((pitch * 2) >> (6 - octave)) * int(mult * 256) >> 8


def slide_path(note, ticks, split=1):
    """Semitones that a note's slides add to its written pitch in each of its ticks, each of them cut into `split` parts."""
    level, slides = 0.0, []
    if note.penv:
        kind, delay, length, semitones = note.penv
        # a slide from below note 0 wraps around and comes down from far above
        level = 0.0 if kind == "to" else float((note.key - semitones) % 256 - note.key)
        slides.append((delay, length, semitones if kind == "to" else 0))
    slides += [(start, length, goal - note.key) for start, length, goal in note.glides]
    path = [level] * (ticks * split)
    for start, length, goal in slides:
        level = path[start * split - 1] if 0 < start * split <= len(path) else level
        step = int((goal - level) * 256 / max(1, length)) / 256  # the program's steps have 8 bits after the point
        for i in range(start * split, len(path)):
            age = (i + 0.5) / split - start
            path[i] = level + step * age if age < length else goal - note.tune / 256  # a slide ends without the fine tuning
    return path


def triangle(cycles):
    """The shape of a vibrato: from 0 up to 1, down to -1 and back to 0 in one cycle."""
    return abs((cycles + 0.75) % 1 * 4 - 2) - 1


def vibrato_path(note, ticks, split=1):
    """Semitones that a note's vibrato adds in each of its ticks, each of them cut into `split` parts."""
    delay, rate, extent = note.vib
    depth = extent & 15 if extent > SEMITONE_VIBRATO else extent / 256
    return [depth * triangle(rate / 256 * max(0.0, (i + 0.5) / split - delay)) for i in range(ticks * split)]


# --- Instruments --------------------------------------------------------------------------------------------------------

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
                s = signed16(s << 1) >> 1
                p2, p1 = p1, s
                out.append(s)
        pos = loop if header & 3 == 3 else pos + 9
    return out


def signed16(word):
    word &= 0xFFFF
    return word - 0x10000 if word & 0x8000 else word


def sample_blocks(ram, inst):
    """(start, loop start, blocks, blocks in the loop) of an instrument's sample; one that ends has none in its loop."""
    assert 0 <= inst < 64, "SNES instruments go from 0 to 63"
    srcn = ram[INST_TABLE + 6 * inst]
    start, loop = struct.unpack_from("<HH", ram, DIR_TABLE + 4 * (srcn & 0x1F if srcn & 0x80 else srcn))
    blocks, pos = 1, start
    while not ram[pos] & 1:
        pos += 9
        blocks += 1
    loops = ram[pos] & 2
    return start, loop, blocks, (pos - loop) // 9 + 1 if loops else 0


@dataclass
class Instrument:
    mult: float  # pitch multiplier
    adsr: tuple  # DSP ADSR1 and ADSR2
    pcm: list    # its sample, once through
    loop: int    # sample from which it repeats, or -1


class Instruments:
    """The instruments of one song, decoded on first use."""

    def __init__(self, ram):
        self.ram, self.cache = ram, {}

    def __getitem__(self, i):
        if i not in self.cache:
            row = self.ram[INST_TABLE + 6 * i:INST_TABLE + 6 * i + 6]
            assert not row[0] & 0x80, f"instrument {i} is a noise instrument"
            start, loop, blocks, loop_blocks = sample_blocks(self.ram, i)
            self.cache[i] = Instrument(row[4] + row[5] / 256.0, (row[1], row[2]), decode_blocks(self.ram, start, loop, blocks),
                                       (loop - start) // 9 * 16 if loop_blocks else -1)
        return self.cache[i]
