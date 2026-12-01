#!/usr/bin/env python3
"""Restore instrument parts the GBA port left out of some MOTHER 2 songs by converting the SNES (N-SPC) channels to M4A tracks.

Writes src/data/m2-music-channels.bin and src/m2-music-channels.asm; run with -h for the arguments."""
import argparse
import bisect
import math
import statistics
import struct
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parent.parent
ROM_BASE = 0x8000000
FREE_ROM = 0xD80000    # unused ROM offsets 0xD80000-0xE7FFFF belong to this tool
SONG_TABLE = 0x10B530  # 8-byte entries: header pointer, two player numbers
MAX_TRACKS = 8         # track slots of the music player


@dataclass
class Part:
    channel: int  # SNES channel to restore
    voices: dict  # SNES instrument -> GBA voice that plays it in this song
    ref: list     # (GBA track, SNES channel) pairs the port converted: the reference for levels and for an echo's pitch
    echo: bool = False  # a copy of a track the port kept: take that track's pitch so the pair stays in tune


@dataclass
class Song:
    gba: int
    snes: int
    tempo: int     # M4A TEMPO value of the song's tracks
    length: int    # GBA song length in ticks
    loop: int      # GBA tick the tracks jump back to
    timeline: list # (SNES start, SNES end, GBA start): where each SNES stretch plays on the GBA
    parts: list


PORT_PAIRS_125 = [(2, 3), (4, 5), (3, 4)]  # the three melodic tracks the port kept in song 125
PORT_PAIRS_151 = [(3, 4), (4, 1), (5, 7)]  # the three tracks of song 151 with notes of their own (the other three are ties)
SONGS = [
    Song(125, 125, 45, 4752, 0, [(0, 2376, 0), (0, 2376, 2380)],
         [Part(2, {10: 10}, PORT_PAIRS_125), Part(6, {10: 10}, PORT_PAIRS_125)]),
    Song(58, 58, 75, 1920, 0, [(0, 1920, 0)],
         [Part(6, {27: 33}, [(3, 3)], echo=True), Part(7, {31: 31}, [(1, 0)], echo=True)]),
    Song(144, 144, 75, 2400, 1632, [(2, 1634, 0), (1634, 2018, 1632), (1634, 2018, 2016)],
         [Part(7, {31: 31}, [(1, 0)], echo=True)]),
    Song(101, 101, 50, 1596, 0, [(0, 1191, 0), (807, 1191, 1191), (1191, 1206, 1575)],
         [Part(3, {11: 11, 8: 8}, [(2, 2), (4, 5)]), Part(7, {8: 8}, [(2, 2), (4, 5)])]),
    Song(151, 151, 46, 1344, 0, [(0, 960, 0), (576, 960, 960)],  # the SNES song ends at 960; its last 384 ticks play again to fill 1344
         [Part(5, {11: 11}, PORT_PAIRS_151), Part(6, {11: 11}, PORT_PAIRS_151)]),
]

# --- SNES side: N-SPC songs ---------------------------------------------------------------------------------------------
DATASET, PACK_TABLE = 0x4CAA5, 0x4CCE2  # Japanese ROM: song-to-pack table, pack pointers
SONG_PTRS, INST_TABLE, DIR_TABLE = 0x2E48, 0x6E00, 0x6C00  # addresses in SPC RAM
PITCH_TABLE = [2143, 2270, 2405, 2548, 2700, 2860, 3030, 3211, 3402, 3604, 3818, 4045, 4286]
CMD_LEN = [1, 1, 2, 3, 0, 1, 2, 1, 2, 1, 1, 3, 0, 1, 2, 3, 1, 3, 3, 0, 1, 3, 0, 3, 3, 3, 1, 2, 0, 0, 0]  # commands 0xE0-0xFE
CMD_NAME = {0xE0: "inst", 0xE1: "pan", 0xE2: "panfade", 0xE3: "vibrato", 0xE4: "vibrato_off", 0xE9: "gtranspose", 0xEA: "ctranspose",
            0xED: "vol", 0xEE: "volfade", 0xEF: "call", 0xF1: "penv_to", 0xF2: "penv_from", 0xF3: "penv_off",
            0xF4: "tune", 0xFA: "perc_base"}
GATE = [0x32, 0x65, 0x7F, 0x98, 0xB2, 0xCB, 0xE5, 0xFC]
VELOCITY = [0x19, 0x32, 0x4C, 0x65, 0x72, 0x7F, 0x8C, 0x98, 0xA5, 0xB2, 0xBF, 0xCC, 0xD8, 0xE5, 0xF2, 0xFC]


@dataclass
class PortNote:
    vel: int
    vol: int
    voice: int
    pitch: float  # key + KEYSH + TUNE + BEND, in semitones
    length: int   # ticks


@dataclass
class Note:
    tick: int
    dur: int
    key: int        # note number after transposes, -1 for rests and ties
    kind: str       # note, tie or rest
    inst: int
    gate: int
    vel: int
    tune: int
    pan: float      # 0-20 at the note start, fades included
    pan_fade: tuple # (start, length, from, to) of the pan fade running at the note start, or None
    volume: float   # channel volume 0-255 at the note start, fades included
    vib: tuple      # (delay, rate, extent) or None
    penv: tuple     # ("to" or "from", delay, length, semitones) or None


def u16(ram, a):
    return ram[a] | (ram[a + 1] << 8)


def signed(b):
    return b - 256 if b > 127 else b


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
                p += CMD_LEN[b - 0xE0]
        else:
            t += dur


def fade_volume(events, tick):
    """Channel volume at `tick` from the vol and volfade (duration, target) events; a fade starts from the volume reached so far."""
    volume, fade = 255.0, None

    def reached(t):
        if fade is None:
            return volume
        start, length, v0, v1 = fade
        return v0 + (v1 - v0) * min(1.0, (t - start) / max(1, length))

    for t, name, args in events:
        if t > tick:
            break
        if name == "vol":
            volume, fade = args[0], None
        elif name == "volfade":
            volume = reached(t)
            fade = (t, args[0], volume, args[1])
    return reached(tick)


def pan_state(events, tick):
    """(pan at `tick`, pan fade running then as (start, length, from, to) or None) from the pan and panfade events."""
    pan, fade = 10.0, None

    def settled(t):
        if fade is None or t >= fade[0] + fade[1]:
            return fade[3] if fade else pan
        return fade[2] + (fade[3] - fade[2]) * (t - fade[0]) / max(1, fade[1])

    for t, name, args in events:
        if t > tick:
            break
        if name == "pan":
            pan, fade = args[0] & 0x1F, None
        elif name == "panfade":
            pan = settled(t)
            fade = (t, args[0], pan, args[1] & 0x1F)
    pan = settled(tick)
    return pan, (fade if fade and tick < fade[0] + fade[1] else None)


def decode_channels(ram, track):
    """Notes of the eight channels for one walk through the pattern list, up to its loop jump."""
    notes = [[] for _ in range(8)]
    events = [[] for _ in range(8)]
    state = [dict(inst=0, tune=0, gate=0, vel=0, dur=0, ctr=0, vib=None, penv=None) for _ in range(8)]
    glob = dict(gtr=0, perc=0)
    ptr, t0 = u16(ram, SONG_PTRS + 2 * track), 0
    for _ in range(300):
        word = u16(ram, ptr)
        ptr += 2
        if word == 0 or (word < 0x100 and word not in (0x80, 0x81)):
            break
        if word < 0x100:
            continue
        starts = [u16(ram, word + 2 * c) for c in range(8)]
        length = min(stream_length(ram, a, state[c]["dur"]) for c, a in enumerate(starts) if a >= 0x100)
        for c, a in enumerate(starts):
            if a >= 0x100:
                run_stream(ram, a, t0, length, state[c], glob, notes[c], events[c])
        t0 += length
    return notes


def run_stream(ram, addr, t0, limit, st, glob, notes, events):
    t, p, call = 0, addr, None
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
            args = list(ram[p:p + CMD_LEN[b - 0xE0]])
            p += len(args)
            name = CMD_NAME.get(b)
            if name == "inst":
                st["inst"] = args[0] if args[0] < 0x80 else args[0] - 0xCA + glob["perc"]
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
            kind = "rest" if b == 0xC9 else "tie" if b == 0xC8 else "note"
            if b >= 0xCA:
                inst, key = b - 0xCA + glob["perc"], 0x24 + glob["gtr"] + st["ctr"]
            else:
                inst, key = st["inst"], (b & 0x7F) + glob["gtr"] + st["ctr"] if kind == "note" else -1
            pan, pan_fade = pan_state(events, t0 + t)
            notes.append(Note(t0 + t, dur, key, kind, inst, st["gate"], st["vel"], st["tune"], pan, pan_fade,
                              fade_volume(events, t0 + t), st["vib"], st["penv"]))
            t += dur


def sounding_notes(notes):
    """[(note, ticks it sounds)]: a tie extends the note before it, and the gate only cuts the last segment."""
    out = []
    for n in notes:
        if n.kind == "tie" and out:
            note, sound, full = out[-1]
            out[-1] = (note, full + max(1, n.dur * GATE[n.gate] // 256), full + n.dur)
        elif n.kind == "note":
            out.append((n, max(1, n.dur * GATE[n.gate] // 256), n.dur))
    return [(n, sound) for n, sound, _ in out]


def dsp_pitch(note, mult):
    """The DSP pitch register the SPC engine writes for a note number (plus fraction) and instrument multiplier."""
    hi, lo = int(note), int(round((note - int(note)) * 256)) & 0xFF
    w = hi * 256 + lo
    w += hi - 0x34 if hi >= 0x34 else 2 * (hi - 0x13) if hi < 0x13 else 0
    hi, lo = ((w >> 8) & 0xFF if w >= 0 else 0), w & 0xFF
    octave, semi = divmod(hi, 12)
    a, b = PITCH_TABLE[semi], PITCH_TABLE[semi + 1]
    p = a + ((lo * (b - a)) >> 8)
    p = (p * 2) >> (6 - octave) if octave <= 6 else p * 2 << (octave - 6)
    return (p * int(mult * 256)) >> 8


def brr_decode(ram, start):
    """(16-bit samples, loops) of a BRR sample."""
    pcm, pos, p1, p2 = [], start, 0, 0
    while True:
        header = ram[pos]
        rng, flt = header >> 4, (header >> 2) & 3
        for byte in ram[pos + 1:pos + 9]:
            for nib in (byte >> 4, byte & 15):
                nib -= 16 if nib >= 8 else 0
                s = (nib << rng) >> 1 if rng <= 12 else (-2048 if nib < 0 else 0)
                if flt == 1:
                    s += p1 + ((-p1) >> 4)
                elif flt == 2:
                    s += (p1 << 1) + ((-((p1 << 1) + p1)) >> 5) - p2 + (p2 >> 4)
                elif flt == 3:
                    s += (p1 << 1) + ((-(p1 + (p1 << 2) + (p1 << 3))) >> 6) - p2 + (((p2 << 1) + p2) >> 4)
                s = ((max(-32768, min(32767, s)) << 1) & 0xFFFF)
                s = (s - 0x10000 if s >= 0x8000 else s) >> 1
                p2, p1 = p1, s
                pcm.append(s)
        pos += 9
        if header & 1:
            return pcm, bool(header & 2)


# --- Levels: the energy of a note with the sample, pitch and envelope each side gives it ------------------------------------
OUT_RATE = 32000  # output samples per second of the model
WINDOW = 320      # 10 ms: the model sums the squared level of each window
FRAME = 536       # output samples per M4A envelope step (a 59.7 Hz frame)
TAIL = 0.4        # seconds after a note ends that still count: the release
DSP_PERIOD = [0, 2048, 1536, 1280, 1024, 768, 640, 512, 384, 320, 256, 192, 160, 128, 96, 80,
              64, 48, 40, 32, 24, 20, 16, 12, 10, 8, 6, 5, 4, 3, 2, 1]  # output samples between DSP envelope steps, per rate index


class Waveform:
    """A sample prepared for window levels: running sums of its squares and the mean square of its loop."""

    def __init__(self, pcm, loop, full_scale):
        self.length, self.loop = len(pcm), loop
        self.sums = [0.0, *accumulate((x / full_scale) ** 2 for x in pcm)]
        self.loop_square = (self.sums[-1] - self.sums[loop]) / (self.length - loop) if loop >= 0 else 0.0

    def window_levels(self, step, windows):
        """RMS level in each window when the sample plays `step` sample points per output sample."""
        levels = []
        for w in range(windows):
            first, last = w * WINDOW * step, (w + 1) * WINDOW * step
            total = self.sums[min(int(last), self.length)] - self.sums[min(int(first), self.length)]
            if last > self.length and self.loop >= 0:
                total += (last - max(first, self.length)) * self.loop_square
            levels.append(math.sqrt(total / (last - first)))
        return levels


def snes_envelope(adsr, hold, windows):
    """Level (0-1) of the DSP's ADSR envelope in each window of a note keyed on for `hold` samples, then released."""
    adsr1, adsr2 = adsr
    assert adsr1 & 0x80, "GAIN envelopes are not modeled"
    attack, decay = (adsr1 & 15) * 2 + 1, ((adsr1 >> 4) & 7) * 2 + 16
    boundary, sustain = adsr2 >> 5, adsr2 & 31
    steps, level, t = [], 0, 0  # (sample, level from there on)
    while t < hold and level < 0x7E0:
        level += 1024 if attack == 31 else 32
        steps.append((t, level))
        t += DSP_PERIOD[attack]
    level = 0x7FF if level >= 0x7E0 else level
    steps.append((t, level))
    while t < hold and (level >> 8) > boundary:
        level -= ((level - 1) >> 8) + 1
        t += DSP_PERIOD[decay]
        steps.append((t, level))
    while t < hold and sustain and level:
        level -= ((level - 1) >> 8) + 1
        t += DSP_PERIOD[sustain]
        steps.append((t, level))
    times = [step[0] for step in steps]

    def level_at(sample):
        return steps[max(0, bisect.bisect_right(times, sample) - 1)][1]

    centers = [w * WINDOW + WINDOW // 2 for w in range(windows)]
    # after key-off the DSP lowers the level by 8 (of 2047) every output sample
    return [(level_at(c) if c < hold else max(0, level_at(hold) - 8 * (c - hold))) / 0x7FF for c in centers]


def gba_envelope(adsr, hold, windows):
    """Level (0-1) of an M4A envelope, stepped once per frame, in each window of a note held for `hold` samples."""
    attack, decay, sustain, release = adsr
    level, phase, frames = 0, "attack", []
    for frame in range(windows * WINDOW // FRAME + 1):
        if frame * FRAME >= hold:
            level = level * release // 256
        elif phase == "attack":
            level = min(255, level + attack)
            phase = "decay" if level == 255 else phase
        elif phase == "decay":
            level = level * decay // 256
            if level <= sustain:
                level, phase = sustain, "sustain"
        frames.append(level / 255)
    return [frames[(w * WINDOW + WINDOW // 2) // FRAME] for w in range(windows)]


@dataclass
class Instrument:
    mult: float  # pitch multiplier
    adsr: tuple  # DSP ADSR1 and ADSR2
    wave: Waveform


class Instruments:
    """SNES instruments of one song, decoded on first use."""

    def __init__(self, ram):
        self.ram, self.cache = ram, {}

    def __getitem__(self, i):
        if i not in self.cache:
            row = self.ram[INST_TABLE + 6 * i:INST_TABLE + 6 * i + 6]
            assert not row[0] & 0x80, f"instrument {i} is a noise instrument"
            start, loop = struct.unpack_from("<HH", self.ram, DIR_TABLE + 4 * row[0])
            pcm, loops = brr_decode(self.ram, start)
            loop_start = (loop - start) // 9 * 16 if loops else -1
            self.cache[i] = Instrument(row[4] + row[5] / 256.0, (row[1], row[2]), Waveform(pcm, loop_start, 32768))
        return self.cache[i]


# --- GBA side: M4A songs ------------------------------------------------------------------------------------------------
WAIT = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
        28, 30, 32, 36, 40, 42, 44, 48, 52, 54, 56, 60, 64, 66, 68, 72, 76, 78, 80, 84, 88, 90, 92, 96]
ONE_BYTE_ARG = {0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xC1, 0xC2, 0xC3, 0xC4, 0xC5, 0xC8}
WAIT_BYTE, GOTO, NOTE_BASE, EOT, TIE = 0x80, 0xB2, 0xCF, 0xCE, 0xCF
PAN_STEP = 6  # ticks between PAN commands while a pan fade runs under a note
KEYSH, VOICE, VOL, PAN, BEND, BENDR, LFOS, LFODL, MOD, MODT, TUNE = 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xC1, 0xC2, 0xC3, 0xC4, 0xC5, 0xC8


@dataclass
class GbaVoice:
    rate: float  # sample rate at key 60, in Hz
    adsr: tuple  # M4A attack, decay, sustain and release
    wave: Waveform


class Gba:
    def __init__(self, path):
        self.rom = Path(path).read_bytes()
        self.voices = {}

    def u32(self, addr):
        return struct.unpack_from("<I", self.rom, addr - ROM_BASE)[0]

    def header(self, song):
        """(header bytes before the track pointers, track addresses) of a song-table entry."""
        ptr = self.u32(ROM_BASE + SONG_TABLE + 8 * song)
        count = self.rom[ptr - ROM_BASE]
        return bytes(self.rom[ptr - ROM_BASE:ptr - ROM_BASE + 8]), [self.u32(ptr + 8 + 4 * k) for k in range(count)]

    def voice(self, group, index):
        """The direct-sound voice `index` of a voicegroup."""
        if (group, index) not in self.voices:
            entry = group - ROM_BASE + 12 * index
            o = self.u32(group + 12 * index + 4) - ROM_BASE
            status, freq, loop, size = struct.unpack_from("<HIII", self.rom, o + 2)
            pcm = [signed(x) for x in self.rom[o + 16:o + 16 + size]]
            wave = Waveform(pcm, loop if status & 0x4000 else -1, 128)
            self.voices[group, index] = GbaVoice(freq / 1024.0, tuple(self.rom[entry + 8:entry + 12]), wave)
        return self.voices[group, index]

    def track_notes(self, addr):
        """{tick: PortNote} for a track, following PATT and REPT up to its GOTO or FINE."""
        notes, stack, repeats = {}, [], {}
        t, p, vol, voice, vel, last = 0, addr - ROM_BASE, 100, 0, 100, None
        key, keysh, tune, bend, bend_range = 60, 0, 64, 64, 2
        while True:
            b = self.rom[p]
            p += 1
            if b < 0x80:
                p, b = p - 1, last
            elif b >= 0xBD:
                last = b
            if 0x80 <= b <= 0xB0:
                t += WAIT[b - 0x80]
            elif b in (0xB1, 0xB2):
                return notes
            elif b == 0xB3:
                stack.append(p + 4)
                p = self.u32(ROM_BASE + p) - ROM_BASE
            elif b == 0xB4 and stack:
                p = stack.pop()
            elif b == 0xB5:
                count, target = self.rom[p], self.u32(ROM_BASE + p + 1) - ROM_BASE
                p += 5
                done = repeats.get(p, 0) + 1
                if count == 0 or done < count:
                    repeats[p], p = done, target
                else:
                    repeats.pop(p, None)
            elif b == 0xB9:
                p += 3
            elif b == 0xCD:
                p += 2
            elif b in ONE_BYTE_ARG:
                arg = self.rom[p]
                if b == VOICE:
                    voice = arg
                elif b == VOL:
                    vol = arg
                elif b == TUNE:
                    tune = arg
                elif b == BEND:
                    bend = arg
                elif b == BENDR:
                    bend_range = arg
                elif b == KEYSH:
                    keysh = signed(arg)
                p += 1
            elif b == EOT:
                p += self.rom[p] < 0x80
            elif b >= NOTE_BASE:
                if self.rom[p] < 0x80:
                    key, p = self.rom[p], p + 1
                extra = 0
                if self.rom[p] < 0x80:
                    vel, p = self.rom[p], p + 1
                    if b != TIE and self.rom[p] < 4:
                        extra, p = self.rom[p], p + 1
                if b != TIE:
                    pitch = key + keysh + (tune - 64) / 64 + (bend - 64) * bend_range / 64
                    notes[t] = PortNote(vel, vol, voice, pitch, WAIT[b - NOTE_BASE] + extra)


# --- Conversion -------------------------------------------------------------------------------------------------------
def gba_ticks(timeline, tick):
    """Every GBA tick at which the SNES tick plays."""
    return [gba + tick - start for start, end, gba in timeline if start <= tick < end]


class EnergyModel:
    """Energy of notes on both sides of one song (unit amplitude on the GBA side), each with its own sample, pitch and envelope."""

    def __init__(self, tempo):
        self.tick = OUT_RATE * 60 / (48 * tempo)  # output samples per tick: the tempo is half the beats per minute, 24 ticks a beat
        self.cache = {}

    def _energy(self, wave, adsr, envelope, step, ticks):
        hold = round(ticks * self.tick)
        key = (id(wave), adsr, envelope, round(step, 4), hold)
        if key not in self.cache:
            windows = math.ceil((hold + TAIL * OUT_RATE) / WINDOW)
            levels = wave.window_levels(step, windows)
            self.cache[key] = sum((level * env) ** 2 for level, env in zip(levels, envelope(adsr, hold, windows)))
        return self.cache[key]

    def snes(self, instrument, note, ticks):
        """Energy of an SNES note that sounds for `ticks`, at its channel volume and velocity."""
        step = dsp_pitch(note.key + note.tune / 256.0, instrument.mult) / 4096
        amplitude = note.volume / 255 * VELOCITY[note.vel] / 252
        return amplitude ** 2 * self._energy(instrument.wave, instrument.adsr, snes_envelope, step, ticks)

    def gba(self, voice, pitch, ticks):
        """Energy of a GBA note at full velocity and track volume, with `pitch` in semitones, that sounds for `ticks`."""
        step = voice.rate * 2 ** ((pitch - 60) / 12) / OUT_RATE
        return self._energy(voice.wave, voice.adsr, gba_envelope, step, ticks)


def port_energy_db(model, gba, group, song, part, instruments, notes, tracks):
    """Energy of the port's notes against the SNES notes they came from, summed over the `ref` pairs (dB)."""
    port = snes = 0.0
    for gba_track, channel in part.ref:
        kept = gba.track_notes(tracks[gba_track])
        for n, sound in sounding_notes(notes[channel]):
            ticks = gba_ticks(song.timeline, n.tick)
            if ticks and ticks[0] in kept:
                note = kept[ticks[0]]
                port += (note.vol / 127 * note.vel / 127) ** 2 * model.gba(gba.voice(group, note.voice), note.pitch, note.length)
                snes += model.snes(instruments[n.inst], n, sound)
    return 10 * math.log10(port / snes)


def same_sample(gba, group, instruments, inst, voice):
    """Whether the GBA voice has the SNES sample's length (its loop, if both loop), so one key gives one pitch."""
    snes, wave = instruments[inst].wave, gba.voice(group, voice).wave
    both_loop = snes.loop >= 0 and wave.loop >= 0
    cycles = (wave.length - wave.loop) / (snes.length - snes.loop) if both_loop else wave.length / snes.length
    return 0.9 < cycles < 1.1


def exact_key(gba, group, instruments, inst, voice, note, tune):
    """GBA key (fractional) at which the voice plays SNES note `note` at the SNES sample rate."""
    rate = 32000.0 * dsp_pitch(note + tune / 256.0, instruments[inst].mult) / 4096.0
    return 60 + 12 * math.log2(rate / gba.voice(group, voice).rate)


def port_detune(gba, group, song, part, instruments, notes, tracks):
    """Median semitones by which the port plays an echo's source above the SNES pitch."""
    errors = []
    for gba_track, channel in part.ref:
        port = gba.track_notes(tracks[gba_track])
        for n, _ in sounding_notes(notes[channel]):
            ticks = gba_ticks(song.timeline, n.tick)
            if ticks and ticks[0] in port and same_sample(gba, group, instruments, n.inst, port[ticks[0]].voice):
                errors.append(port[ticks[0]].pitch - exact_key(gba, group, instruments, n.inst, port[ticks[0]].voice, n.key, n.tune))
    return statistics.median(errors) if errors else 0.0


VIBRATO_RATE = 0.75     # LFOS per SNES vibrato rate; the port's songs scatter around 0.5 to 0.75
VIBRATO_DEPTH = 1 / 24  # MOD per SNES vibrato extent: the median of the 230 channels the port converted (about 3 for an extent of 70)
PAN_STEP = 6            # ticks between PAN commands under a pan fade: a 96-tick sweep takes 16
SETUP, LABEL, TIE_END, NOTE, SLIDE = range(5)  # order of the operations that share a tick


def wait_bytes(ticks):
    out = bytearray()
    while ticks > 0:
        step = max(i for i in range(1, 49) if WAIT[i] <= ticks)
        out.append(WAIT_BYTE + step)
        ticks -= WAIT[step]
    return out


def note_bytes(key, vel, length):
    """A note of `length` ticks; anything past 99 ticks is a tie that an EOT ends."""
    if length > 99:
        return bytes([TIE, key, vel]), True
    idx = max(i for i in range(1, 49) if WAIT[i] <= length)
    return bytes([NOTE_BASE + idx, key, vel] + ([length - WAIT[idx]] if length > WAIT[idx] else [])), False


def bend_path(penv, bend_range):
    """(bend at the note start, [(ticks after the start, bend)]) of an SNES pitch envelope, with the key on the written pitch.

    "to" slides up by `semitones` after `delay`; "from" starts that far below and slides up to the key."""
    kind, delay, length, semitones = penv
    shift = round(signed(semitones) * 64 / bend_range)
    first, last = (64, 64 + shift) if kind == "to" else (64 - shift, 64)
    steps = max(1, length // 2)
    return first, [(delay + round(length * i / steps), first + round((last - first) * i / steps)) for i in range(1, steps + 1)]


def pan_value(pan):
    return min(127, round(pan * 127 / 20))


def pan_steps(note, sound):
    """[(ticks after the note starts, M4A pan)] while an SNES pan fade runs under the note; unchanged values are left out."""
    start, length, pan_from, pan_to = note.pan_fade
    steps, last = [], pan_value(note.pan)
    for after in range(PAN_STEP, sound, PAN_STEP):
        value = pan_value(pan_from + (pan_to - pan_from) * min(1.0, (note.tick + after - start) / max(1, length)))
        if value != last:
            steps.append((after, value))
            last = value
    return steps


class Op(NamedTuple):
    tick: int
    order: int
    data: bytes
    label: bool = False  # the loop label sits where this operation's bytes start


@dataclass
class Planned:
    note: Note
    sound: int          # ticks it sounds
    voice: int          # GBA voice
    key: float          # GBA key, fractional
    amplitude: float    # track volume times velocity, as a fraction of full scale


@dataclass
class Setup:
    volume: int         # track volume: the loudest note gets full velocity
    bend_range: int     # semitones of a full BEND
    tune: dict          # GBA voice -> TUNE for the fractional part of its keys


@dataclass
class State:
    """The settings the track's commands have made so far."""
    voice: int
    pan: int
    lfo: tuple
    bend: int


def lfo_values(note):
    """(LFOS, LFODL, MOD) of the vibrato a note starts with."""
    if not note.vib:
        return (0, 0, 0)
    delay, rate, extent = note.vib
    step = rate if rate <= 128 else 256 - rate  # the SNES adds the rate to an 8-bit phase each tick, so a fast rate wraps to a slow wobble
    return (min(127, round(step * VIBRATO_RATE)), min(127, delay), max(1, round(extent * VIBRATO_DEPTH)))


def commands_at_start(setup, state):
    return bytes([KEYSH, 0, VOL, setup.volume, BENDR, setup.bend_range, MODT, 0, VOICE, state.voice, TUNE, setup.tune[state.voice],
                  PAN, state.pan, LFOS, state.lfo[0], LFODL, state.lfo[1], MOD, state.lfo[2], BEND, 64])


def plan_part(song, part, gba, group, instruments, notes, tracks, exact):
    """The notes of a restored channel with GBA voice, key and amplitude, scaled to the port's energy per SNES energy."""
    assert {n.inst for n in notes[part.channel] if n.kind == "note"} <= part.voices.keys()
    assert all(same_sample(gba, group, instruments, inst, voice) for inst, voice in part.voices.items())
    detune = port_detune(gba, group, song, part, instruments, notes, tracks) if part.echo and not exact else 0.0
    model = EnergyModel(song.tempo)
    plan, snes_energy, gba_energy = [], 0.0, 0.0
    for n, sound in sounding_notes(notes[part.channel]):
        voice = part.voices[n.inst]
        key = exact_key(gba, group, instruments, n.inst, voice, n.key, n.tune) + detune
        amplitude = n.volume / 255 * VELOCITY[n.vel] / 252
        plan.append(Planned(n, sound, voice, key, amplitude))
        snes_energy += model.snes(instruments[n.inst], n, sound)
        gba_energy += amplitude ** 2 * model.gba(gba.voice(group, voice), key, sound)
    port_db = port_energy_db(model, gba, group, song, part, instruments, notes, tracks)
    scale = math.sqrt(10 ** (port_db / 10) * snes_energy / gba_energy)
    for p in plan:
        p.amplitude *= scale
    assert max(p.amplitude for p in plan) <= 1, "the part needs more than full velocity and track volume"
    return plan, dict(port_db=round(port_db, 1), gain_db=round(20 * math.log10(scale), 1), detune=round(detune, 2))


def track_setup(plan, part):
    # TUNE covers the fractional part of a voice's keys; each note then takes the nearest whole key
    tune = {v: 64 + round(statistics.median((p.key - math.floor(p.key) + 0.5) % 1 - 0.5 for p in plan if p.voice == v) * 64)
            for v in part.voices.values()}
    reach = max((abs(signed(p.note.penv[3])) for p in plan if p.note.penv), default=0)
    assert reach <= 24
    return Setup(min(127, math.ceil(127 * max(p.amplitude for p in plan))), 12 if reach <= 12 else 24, tune)


def note_ops(tick, p, next_tick, state, setup, song_length):
    """The operations of one note onset: changed settings and the note, a tie's end, and the slides and pan fade under it."""
    n, pan, lfo = p.note, pan_value(p.note.pan), lfo_values(p.note)
    first_bend, bend_steps = bend_path(n.penv, setup.bend_range) if n.penv else (64, [])
    commands = bytearray()
    if state.voice != p.voice:
        commands += bytes([VOICE, p.voice, TUNE, setup.tune[p.voice]])
    if state.pan != pan:
        commands += bytes([PAN, pan])
    if state.lfo != lfo:
        commands += bytes([LFOS, lfo[0], LFODL, lfo[1], MOD, lfo[2]])
    if state.bend != first_bend:
        commands += bytes([BEND, first_bend])
    state.voice, state.pan, state.lfo, state.bend = p.voice, pan, lfo, first_bend
    key = round(p.key - (setup.tune[p.voice] - 64) / 64)
    assert 0 <= key <= 127
    velocity = max(1, min(127, round(127 * p.amplitude / (setup.volume / 127))))
    body, is_tie = note_bytes(key, velocity, p.sound)
    ops = [Op(tick, NOTE, bytes(commands) + body)]
    if is_tie:
        ops.append(Op(min(tick + p.sound, song_length), TIE_END, bytes([EOT, key])))
    bends = [(after, value) for after, value in bend_steps if tick + after < next_tick]
    pans = [(after, value) for after, value in pan_steps(n, p.sound) if tick + after < next_tick] if n.pan_fade else []
    ops += [Op(tick + after, SLIDE, bytes([BEND, value])) for after, value in bends]
    ops += [Op(tick + after, SLIDE, bytes([PAN, value])) for after, value in pans]
    state.bend = bends[-1][1] if bends else state.bend
    state.pan = pans[-1][1] if pans else state.pan
    return ops


def write_track(song, plan, setup, base):
    """M4A bytes of a restored channel, ending in a jump to the song's loop point."""
    onsets = sorted((tick, i) for i, p in enumerate(plan) for tick in gba_ticks(song.timeline, p.note.tick))
    first = plan[onsets[0][1]].note
    state = State(plan[onsets[0][1]].voice, pan_value(first.pan), lfo_values(first), 64)
    ops, labelled = [], False
    if song.loop > 0:
        ops.append(Op(0, SETUP, commands_at_start(setup, state)))  # the loop point's own setup comes later
    for k, (tick, i) in enumerate(onsets):
        if not labelled and tick >= song.loop:
            ops.append(Op(song.loop, LABEL, commands_at_start(setup, state), True))
            state.bend, labelled = 64, True
        next_tick = onsets[k + 1][0] if k + 1 < len(onsets) else song.length
        ops += note_ops(tick, plan[i], next_tick, state, setup, song.length)
    if not labelled:
        ops.append(Op(song.loop, LABEL, commands_at_start(setup, state), True))
    out, now, label = bytearray(), 0, None
    for op in sorted(ops, key=lambda op: (op.tick, op.order)):
        out += wait_bytes(op.tick - now)
        now = op.tick
        if op.label:
            label = base + len(out)
        out += op.data
    return bytes(out + wait_bytes(song.length - now) + bytes([GOTO]) + struct.pack("<I", label))


def build_track(song, part, gba, group, instruments, notes, base, tracks, exact):
    """M4A bytes for one restored SNES channel and the numbers behind them."""
    plan, info = plan_part(song, part, gba, group, instruments, notes, tracks, exact)
    setup = track_setup(plan, part)
    data = write_track(song, plan, setup, base)
    return data, dict(info, track_vol=setup.volume, tune=setup.tune, notes=len(plan), bytes=len(data))


def main():
    parser = argparse.ArgumentParser(description="Restore instrument parts of MOTHER 2 songs as M4A tracks converted from the SNES.")
    parser.add_argument("snes_rom", type=Path, help="the Japanese MOTHER 2 SNES ROM (read only; the GBA songs were made from it)")
    parser.add_argument("gba_rom", type=Path, nargs="?", default=REPO / "bin" / "m12fresh.gba", help="the game built without this change")
    parser.add_argument("--exact", action="store_true", help="put echoes on the SNES pitch instead of the pitch of the port track they copy")
    args = parser.parse_args()
    jp = args.snes_rom.read_bytes()
    jp = jp[0x200:] if len(jp) % 0x8000 == 0x200 else jp
    gba = Gba(args.gba_rom)
    blob, org_lines = bytearray(), []
    for song in SONGS:
        ram = load_snes_ram(jp, song.snes)
        notes = decode_channels(ram, song.snes)
        instruments = Instruments(ram)
        head, tracks = gba.header(song.gba)
        group = struct.unpack_from("<I", head, 4)[0]
        assert len(tracks) + len(song.parts) <= MAX_TRACKS
        new_tracks = []
        for part in song.parts:
            data, info = build_track(song, part, gba, group, instruments, notes, ROM_BASE + FREE_ROM + len(blob), tracks, args.exact)
            print(f"GBA {song.gba} SNES channel {part.channel}: {info}")
            new_tracks.append(ROM_BASE + FREE_ROM + len(blob))
            blob += data
        blob += bytes(-len(blob) % 4)
        header_at = ROM_BASE + FREE_ROM + len(blob)
        blob += bytes([len(tracks) + len(new_tracks)]) + head[1:] + b"".join(struct.pack("<I", a) for a in tracks + new_tracks)
        org_lines.append((song.gba, header_at))
    (REPO / "src" / "data" / "m2-music-channels.bin").write_bytes(blob)
    lines = ["// Generated by tools/make-music-channels.py; change the tool, not this file.",
             "// SNES instrument parts the GBA port dropped, converted to extra tracks; each song gets a longer header.",
             "", f".org 0x{ROM_BASE + FREE_ROM:X} :: .incbin \"data/m2-music-channels.bin\""]
    lines += [f".org 0x{ROM_BASE + SONG_TABLE + 8 * song:X} :: dw 0x{header:X} //song {song} header" for song, header in org_lines]
    (REPO / "src" / "m2-music-channels.asm").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
