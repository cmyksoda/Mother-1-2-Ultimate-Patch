#!/usr/bin/env python3
"""Convert MOTHER 2 songs from the SNES's own data to M4A tracks: whole songs, or parts that the GBA port left out.

converted_songs.py says which ones, and which GBA voice plays each instrument. A song with a `level` is converted as a whole: the
port's own tracks leave it, and nothing is matched to them.

Writes src/data/m2-music-channels.bin and src/m2-music-channels.asm; run with -h for the arguments."""
import argparse
import bisect
import math
import statistics
import struct
import sys
from collections import defaultdict
from dataclasses import dataclass, field, replace
from itertools import accumulate
from pathlib import Path
from typing import NamedTuple

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I does not look next to the script
from converted_songs import SONGS, Song  # noqa: E402
from snes_music import (  # noqa: E402
    PITCH_LIMIT, SEMITONE_VIBRATO, SNES_RATE, VELOCITY, Course, Instruments, Note, decode_channels, dsp_pitch, load_snes_ram,
    read_snes_rom, slide_path, sounding_notes, vibrato_path)
from song_tracks import (  # noqa: E402
    BEND, BENDR, CLOCKS, EOT, FINE, GOTO, KEYSH, LFODL, LFOS, MOD, MODT, PAN, REPO, ROM_BASE, SONG_TABLE, TEMPO, TIE, TUNE, VOICE,
    VOL, WAIT, play, read_rows, signed, song_header, u32)

FREE_ROM, FREE_END = 0xD80000, 0xDE0000  # unused in the game, between the blocks of make-music-restore.py and make-music-tracks.py
MAX_TRACKS = 8        # track slots of the music player
CENTER = 64           # value of a BEND or TUNE that changes nothing; TUNE has 64 steps for a semitone
LONGEST_NOTE = 99     # ticks of a note command; longer ones are ties
PAN_STEP = 6          # ticks between PAN commands under a pan fade: a 96-tick sweep takes 16
LOWEST_HEARD = 48     # semitones: a slide that goes further than this under its highest pitch can't be heard down there
MOST_CLIPPED = 1.2    # the hardest hits may come out up to 1.6 dB too soft, so that the rest is as loud as the other parts
FASTEST_LFOS = 64     # up to here the engine's vibrato runs evenly
FRAME_TEMPO = 75      # one tick a frame; a note that starts and ends within a frame never sounds
FINEST_LANDING = 0.03 # semitones that a slide may start or end off its note, for the sake of finer steps
RECORDED_KEY = 60     # key at which the waves of glide and growl rows sound right
START, SETUP, LABEL, TEMPO_CHANGE, TIE_END, NOTE, SLIDE = range(7)  # order of the operations that share a tick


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


class EnergyModel:
    """Energy of notes on both sides of one song (unit amplitude on the GBA side), each with its own sample, pitch and envelope."""

    def __init__(self, song):
        self.song = song
        self.waves, self.cache = {}, {}

    def _energy(self, wave, adsr, envelope, step, note, ticks):
        hold = round(ticks * self.song.tick_seconds(note.tick) * OUT_RATE)
        key = (id(wave), adsr, envelope, round(step, 4), hold)
        if key not in self.cache:
            windows = math.ceil((hold + TAIL * OUT_RATE) / WINDOW)
            levels = wave.window_levels(step, windows)
            self.cache[key] = sum((level * env) ** 2 for level, env in zip(levels, envelope(adsr, hold, windows)))
        return self.cache[key]

    def amplitude(self, note):
        """Channel volume times velocity, as a fraction of full scale; in a whole song the velocity alone, squared like on the SNES."""
        velocity = VELOCITY[note.vel] / 252
        return velocity ** 2 if self.song.whole else note.volume / 255 * velocity

    def snes(self, instrument, note, ticks):
        """Energy of an SNES note that sounds for `ticks`, at its channel volume and velocity."""
        if id(instrument) not in self.waves:
            self.waves[id(instrument)] = Waveform(instrument.pcm, instrument.loop, 32768)
        step = dsp_pitch(note.key + note.tune / 256.0, instrument.mult) / 4096
        return self.amplitude(note) ** 2 * self._energy(self.waves[id(instrument)], instrument.adsr, snes_envelope, step, note, ticks)

    def gba(self, voice, pitch, note, ticks):
        """Energy of an SNES note on the GBA, at full velocity and track volume, with `pitch` in semitones, that sounds for `ticks`."""
        step = voice.rate * 2 ** ((pitch - 60) / 12) / OUT_RATE
        return self._energy(voice.wave, voice.adsr, gba_envelope, step, note, ticks)


# --- GBA side: its voices, and the tracks the port kept -------------------------------------------------------------------

@dataclass
class GbaVoice:
    rate: float  # sample rate at key 60, in Hz
    adsr: tuple  # M4A attack, decay, sustain and release
    wave: Waveform
    glide: tuple = None  # (SNES note at key 60, semitones, milliseconds) of a wave that slides by itself


@dataclass
class PortNote:
    vel: int
    vol: int
    voice: int
    pitch: float  # key + KEYSH + TUNE + BEND, in semitones
    length: int   # ticks


class Gba:
    """The unpatched game, with the voices that make-music-restore.py gives it."""

    def __init__(self, path, snes):
        self.rom = path.read_bytes()
        self.snes = snes
        self.voices = {}       # address of a voice record -> GbaVoice
        self.port_voices = {}  # the same as the port had them
        self.unknown = {}      # address of a voice record -> kind of its row, if the converter doesn't model that
        read_rows("music-restore.tsv", self.restore_voice, song_column=1)

    def header(self, song):
        """(header bytes before the track pointers, track addresses) of a song-table entry."""
        at = song_header(self.rom, song)
        return self.rom[at:at + 8], [u32(self.rom, at + 8 + 4 * k) for k in range(self.rom[at])]

    def restore_voice(self, _label, kind, song, voice, *columns):
        """Takes over a row of music-restore.tsv."""
        group = u32(self.rom, song_header(self.rom, int(song)) + 4)
        record = group + 12 * int(voice)

        def envelope(first):
            return tuple(map(int, columns[first:first + 4]))

        if kind == "envelope":
            self.voices[record] = replace(self.voices.get(record) or self.read_voice(record), adsr=envelope(0))
        elif kind == "copy":
            self.voices[record] = replace(self.read_voice(group + 12 * int(columns[0])), adsr=envelope(1))
        elif kind == "wave":
            self.voices[record] = GbaVoice(float(columns[1]), envelope(2), self.snes_wave(song, columns[0]))
        elif kind == "noise":
            self.voices[record] = GbaVoice(SNES_RATE, envelope(1), self.snes_wave(song, columns[0]))
        elif kind == "soft":
            self.voices[record] = GbaVoice(SNES_RATE, envelope(2), self.snes_wave(song, columns[0]))
        elif kind == "glide":
            instrument, key, note, semitones, milliseconds, _why = columns
            slide = int(note) + RECORDED_KEY - int(key), float(semitones), int(milliseconds)
            self.voices[record] = GbaVoice(SNES_RATE, None, self.snes_wave(song, instrument), slide)
        else:
            self.unknown[record] = kind

    def snes_wave(self, song, instrument):
        """An SNES instrument's sample as make-music-restore.py writes it, at full range."""
        original = Instruments(load_snes_ram(self.snes, int(song)))[int(instrument)]
        return Waveform(original.pcm, original.loop, max(map(abs, original.pcm)) * 128 / 127)

    def read_voice(self, record):
        """The direct-sound voice of a record in the unpatched game."""
        at = u32(self.rom, record + 4 - ROM_BASE) - ROM_BASE
        status, freq, loop, size = struct.unpack_from("<HIII", self.rom, at + 2)
        pcm = [signed(x) for x in self.rom[at + 16:at + 16 + size]]
        envelope = tuple(self.rom[record - ROM_BASE + 8:record - ROM_BASE + 12])
        return GbaVoice(freq / 1024.0, envelope, Waveform(pcm, loop if status & 0x4000 else -1, 128))

    def voice(self, group, index, as_port=False):
        """The voice `index` of a voicegroup, as it is now or as the port had it."""
        record = group + 12 * index
        voices = self.port_voices if as_port else self.voices
        assert as_port or record not in self.unknown, f"the converter can't play voice {index} with its `{self.unknown[record]}` row"
        if record not in voices:
            voices[record] = self.read_voice(record)
        return voices[record]

    def track_notes(self, address):
        """{tick: PortNote} for a track of the port, without its ties."""
        notes = {}
        settings = {VOL: 100, VOICE: 0, KEYSH: 0, TUNE: CENTER, BEND: CENTER, BENDR: 2}
        key, velocity = 60, 100
        for tick, token in play(self.rom, address - ROM_BASE):
            if token.cmd in settings:
                settings[token.cmd] = token.args[0]
            elif token.cmd >= TIE:
                key, velocity, extra = (*token.args, *(key, velocity, 0)[len(token.args):])
                if token.cmd != TIE:
                    pitch = key + signed(settings[KEYSH]) + (settings[TUNE] - 64) / 64 + (settings[BEND] - 64) * settings[BENDR] / 64
                    notes[tick] = PortNote(velocity, settings[VOL], settings[VOICE], pitch, CLOCKS[token.cmd - TIE] + extra)
        return notes


@dataclass
class Material:
    """What a song is made from."""
    song: Song
    notes: list         # of each SNES channel
    events: list        # commands of each SNES channel
    instruments: Instruments
    gba: Gba
    group: int          # address of the song's voicegroup
    port_tracks: list   # addresses of the port's own tracks

    def voice(self, index):
        """A voice of the song. Parts next to the port's own tracks are matched to those, so they count with the port's voices."""
        return self.gba.voice(self.group, index, as_port=not self.song.whole)

    def port_pairs(self, part):
        """(SNES note, ticks it sounds, the port's note) for each note that the port kept in the `ref` tracks of a part."""
        for track, channel in part.ref:
            kept = self.gba.track_notes(self.port_tracks[track])
            for note, sound in sounding_notes(self.notes[channel], self.song.gap):
                for tick in gba_ticks(self.song.timeline, note.tick)[:1]:
                    if tick in kept:
                        yield note, sound, kept[tick]


def port_energy_db(material, part):
    """Energy of the port's notes against the SNES notes they came from (dB)."""
    model = EnergyModel(material.song)
    port = snes = 0.0
    for note, sound, kept in material.port_pairs(part):
        port += (kept.vol / 127 * kept.vel / 127) ** 2 * model.gba(material.voice(kept.voice), kept.pitch, note, kept.length)
        snes += model.snes(material.instruments[note.inst], note, sound)
    return 10 * math.log10(port / snes)


def port_detune(material, part):
    """Median semitones by which the port plays an echo's source above the SNES pitch."""
    errors = []
    for note, _, kept in material.port_pairs(part):
        voice, instrument = material.voice(kept.voice), material.instruments[note.inst]
        if same_sample(voice, instrument):
            errors.append(kept.pitch - exact_key(voice, instrument, note))
    return statistics.median(errors) if errors else 0.0


# --- Pitches: keys, tunings, slides and vibratos ----------------------------------------------------------------------------

def gba_ticks(timeline, tick):
    """Every GBA tick at which the SNES tick plays."""
    return [gba + tick - start for start, end, gba in timeline if start <= tick < end]


def same_sample(voice, instrument):
    """Whether the GBA voice has the SNES sample's length (its loop once or several times, if both loop), so one key gives one pitch."""
    wave, length = voice.wave, len(instrument.pcm)
    both_loop = instrument.loop >= 0 and wave.loop >= 0
    cycles = (wave.length - wave.loop) / (length - instrument.loop) if both_loop else wave.length / length
    return cycles > 0.9 and abs(cycles - round(cycles)) < 0.1


def exact_key(voice, instrument, note):
    """GBA key (fractional) at which the voice plays an SNES note at the SNES sample rate."""
    rate = SNES_RATE * dsp_pitch(note.key + note.tune / 256.0, instrument.mult) / 4096.0
    return 60 + 12 * math.log2(rate / voice.rate)


def needs_bends(vibrato, split):
    """Whether the engine's own vibrato can't play one: MOD reaches 8 semitones, and a faster LFOS than 64 loses its place in the wave."""
    return bool(vibrato) and (vibrato[2] >= SEMITONE_VIBRATO + 8 or vibrato[1] / split > FASTEST_LFOS)


def pitch_registers(note, sound, instrument, song):
    """(the SNES's pitch for each GBA tick of a note, or None if it keeps the written one, whether the vibrato is in there).

    The DSP takes 14 bits of a pitch. What climbs past them has its vibrato from before that, so the engine's own would be too shallow."""
    def pitches(offsets):
        return [dsp_pitch(note.key + note.tune / 256.0 + offset, instrument.mult) for offset in offsets]

    slide = slide_path(note, sound, song.split)
    slid = pitches(slide)
    if note.vib and (max(slid[note.vib[0] * song.split:], default=0) >= PITCH_LIMIT or needs_bends(note.vib, song.split)):
        return pitches(a + b for a, b in zip(slide, vibrato_path(note, sound, song.split))), True
    return slid if any(slide) or max(slid) >= PITCH_LIMIT else None, False


def pitch_path(pitches, note, instrument, song):
    """Semitones between a note's written pitch and the one it has in each of its GBA ticks.

    A note that climbs past the DSP's 14 bits falls to zero and climbs again. What nobody hears stays on the last pitch, so that it takes
    no part in the choice of a bend range: a pitch of 0, and a slide that goes on when the sample is over."""
    path, played, last = [], 0.0, next(filter(None, (pitch % PITCH_LIMIT for pitch in pitches)))
    written = dsp_pitch(note.key + note.tune / 256.0, instrument.mult)
    for pitch in pitches:
        if pitch % PITCH_LIMIT and (instrument.loop >= 0 or played < len(instrument.pcm)):
            last = pitch % PITCH_LIMIT
        path.append(12 * math.log2(last / written))
        played += last / 4096 * SNES_RATE * song.tick_seconds(note.tick) / song.split
    return path


def finest_bend_range(path):
    """The smallest range that reaches the whole path of a note and lands its start and its end on their notes, or as near as it can."""
    reach = max(1, math.ceil(max(map(abs, path))))

    def missed(bend_range):
        step = bend_range / 64
        return max(0.0, *(abs(round(semitones / step) * step - semitones) - FINEST_LANDING for semitones in (path[0], path[-1])))

    highest = 63  # the largest BEND is 127
    ranges = [r for r in range(reach, min(127, 2 * reach + 1) + 1) if round(max(path) * 64 / r) <= highest]
    return min(ranges, key=lambda r: (missed(r), r))


def changes(values, every=1):
    """[(ticks after a note starts, value)] for each change of a setting that has these values in the note's ticks."""
    steps, last = [], values[0]
    for after in range(every, len(values), every):
        if values[after] != last:
            last = values[after]
            steps.append((after, last))
    return steps


def lfo_values(note, song):
    """(LFOS, LFODL, MOD) of the vibrato a note starts with."""
    if not note.vib:
        return (0, 0, 0)
    delay, rate, extent = note.vib
    if song.whole:
        # an LFODL makes each note start the wave afresh
        depth = (extent & 15) * 16 if extent > SEMITONE_VIBRATO else round(extent / 16)
        return (round(rate / song.split), max(1, min(127, delay * song.split)), min(127, depth))
    rate = min(rate, 256 - rate)  # what a rate over 128 looks like if one looks once a tick
    return (min(127, round(rate * PORT_VIBRATO_RATE)), min(127, delay), max(1, round(extent * PORT_VIBRATO_DEPTH)))


@dataclass
class Planned:
    """An SNES note as the GBA plays it."""
    note: Note
    sound: int          # ticks it sounds
    voice: int          # GBA voice
    leveled_as: tuple   # (voice, fractional key) whose energy sets its level: its own, or the ones that a recorded note stands in for
    pitch: float        # GBA key, fractional
    path: list          # semitones off that key in each GBA tick, or None if it stays there
    lfo: tuple          # LFOS, LFODL and MOD of its vibrato
    volumes: list       # track volume in each tick, as a fraction of the loudest one
    pans: list          # M4A pan in each tick
    amplitude: float = None  # track volume times velocity, as a fraction of full scale
    gain: int = None    # the voice with whose notes it shares a gain, or None if all notes of the part share one
    key: int = None
    tune: int = CENTER  # TUNE for what the whole key leaves of its pitch
    bend_range: int = None  # semitones of a full BEND, or None if it doesn't bend
    bends: list = field(default_factory=lambda: [(0, CENTER)])  # (GBA ticks after its start, BEND)

    def set_key(self, pitch):
        """The key and TUNE for a fractional key. An overflowing note can fall so low that nobody hears it."""
        assert pitch < 127.5, f"voice {self.voice} would need key {pitch:.0f}, and they end at 127"
        self.key = max(0, round(pitch))
        self.tune = CENTER + round((pitch - round(pitch)) * 64)

    def fit_pitch(self):
        """The note's own key, TUNE and bends. Its key lies in the middle of its path, where half the bend range is enough."""
        if self.path is None:
            self.set_key(self.pitch)
            return
        lowest = min(max(self.path) - LOWEST_HEARD, self.path[-1])
        path = [max(lowest, semitones) for semitones in self.path]
        middle = (max(path) + min(path)) / 2
        self.set_key(self.pitch + middle)
        if max(path) > min(path):
            path = [semitones - middle for semitones in path]
            self.bend_range = finest_bend_range(path)
            bends = [CENTER + round(semitones * 64 / self.bend_range) for semitones in path]
            self.bends = [(0, bends[0]), *changes(bends)]


def chirp(song, note, instrument, path, glides):
    """(voice, path) of the glide wave that slides most like a note by itself, and the bends that are left, against its key 60.

    A chirp is over in a few frames and the engine bends once a frame, so bends alone would go in steps."""
    best = None
    for voice, (start, semitones, milliseconds) in glides.items():
        ahead = 12 * math.log2(dsp_pitch(note.key + note.tune / 256, instrument.mult) / dsp_pitch(start, instrument.mult))
        bends, played = [], 0.0
        for offset in path:
            bends.append(ahead + offset - semitones * min(1, played * 1000 / milliseconds))
            played += song.tick_seconds(note.tick) / song.split * 2 ** (bends[-1] / 12)  # a wave that plays higher slides faster, too
        if best is None or max(bends) - min(bends) < max(best[1]) - min(best[1]):
            best = voice, bends
    return best


# Parts next to the port's own tracks sound like those: one TUNE for a voice, one BENDR for the track, slides in steps of 2 ticks

WIDE_BEND = 24               # semitones of a full BEND in tracks with slides of more than 12, or more if a slide needs it
PORT_VIBRATO_RATE = 0.75     # LFOS per SNES vibrato rate in the port's tracks, which scatter around 0.5 to 0.75
PORT_VIBRATO_DEPTH = 1 / 24  # MOD per SNES vibrato extent there: the median of the 230 channels the port converted


def port_slide(penv, bend_range):
    """[(ticks after a note's start, BEND)] of its slide; its key is on the written pitch."""
    kind, delay, length, semitones = penv
    shift = round(semitones * 64 / bend_range)
    first, last = (CENTER, CENTER + shift) if kind == "to" else (CENTER - shift, CENTER)
    steps = max(1, length // 2)
    return [(0, first), *((delay + round(length * i / steps), first + round((last - first) * i / steps)) for i in range(1, steps + 1))]


def fit_like_port(plan):
    """The keys, TUNEs and bends of a part next to the port's own tracks."""
    reach = max((abs(p.note.penv[3]) for p in plan if p.note.penv), default=0)
    bend_range = max(reach, WIDE_BEND) if reach > 12 else 12
    for p in plan:
        off = statistics.median((q.pitch + 0.5) % 1 - 0.5 for q in plan if q.voice == p.voice)
        p.tune, p.bend_range = CENTER + round(off * 64), bend_range
        p.key = round(p.pitch - (p.tune - CENTER) / 64)
        assert 0 <= p.key <= 127, f"voice {p.voice} would need key {p.key}, and they go from 0 to 127"
        if p.note.penv:
            p.bends = port_slide(p.note.penv, bend_range)


# --- Conversion ---------------------------------------------------------------------------------------------------------

def pan_value(pan):
    return min(127, round(pan * 127 / 20))


def plan_part(material, part):
    """The notes of an SNES channel with their GBA voices and pitches."""
    course = Course(material.events, part.channel)
    detune = port_detune(material, part) if part.echo else 0.0
    notes = sounding_notes(material.notes[part.channel], material.song.gap)
    planned = [plan_note(material, part, note, sound, course, detune) for note, sound in notes]
    return [p for p in planned if p]


def plan_note(material, part, note, sound, course, detune):
    """An SNES note with its GBA voice and pitch, or None if the SNES doesn't play it."""
    song = material.song
    assert note.inst in part.voices, f"`voices` has nothing for SNES instrument {note.inst}, which plays at tick {note.tick}"
    voice, instrument = part.voices[note.inst], material.instruments[note.inst]
    if voice in song.early and sound > 2:
        sound -= 1
    pitches, with_vibrato = pitch_registers(note, sound, instrument, song) if song.whole else (None, False)
    silent = not any(pitches) if pitches else not dsp_pitch(note.key + note.tune / 256, instrument.mult)
    if voice is None or silent:
        return None
    path = pitch_path(pitches, note, instrument, song) if pitches else None
    if isinstance(voice, tuple):
        voice, path = chirp(song, note, instrument, path, {v: material.voice(v).glide for v in voice})
    sample = material.voice(voice)
    fits = sample.glide or voice in song.cut or same_sample(sample, instrument)
    assert fits, f"voice {voice} has another sample than SNES instrument {note.inst}"
    pitch = exact_key(sample, instrument, note) + detune
    leveled_as = voice, pitch
    if sample.glide:
        pitch = RECORDED_KEY
    elif note.tick in part.recorded:
        voice, pitch, path = part.recorded[note.tick], RECORDED_KEY, None
    lfo = (0, 0, 0) if with_vibrato else lfo_values(note, song)
    volumes, pans = course.under(note, sound)
    if pitches:
        volumes = [volume if register else 0.0 for volume, register in zip(volumes, pitches[::song.split])]
    return Planned(note, sound, voice, leveled_as, pitch, path, lfo, volumes if song.whole else [1.0], [pan_value(pan) for pan in pans])


def set_levels(plan, material, part):
    """Scales the notes to the energy of the SNES's, each voice by itself, and returns the gains (dB)."""
    song, model = material.song, EnergyModel(material.song)
    if song.whole:
        level = song.level if part.level is None else part.level
    else:
        level = port_energy_db(material, part)
    snes_energy, gba_energy = defaultdict(float), defaultdict(float)  # of the notes that share a gain
    for p in plan:
        voice, pitch = p.leveled_as
        p.gain = voice if song.whole else None
        p.amplitude = model.amplitude(p.note)
        weight = statistics.fmean(volume ** 2 for volume in p.volumes)
        snes_energy[p.gain] += weight * model.snes(material.instruments[p.note.inst], p.note, p.sound)
        gba_energy[p.gain] += weight * p.amplitude ** 2 * model.gba(material.voice(voice), pitch, p.note, p.sound)
    levels = level if isinstance(level, dict) else dict.fromkeys(gba_energy, level)
    gains = {shared: math.sqrt(10 ** (levels[shared] / 10) * snes_energy[shared] / gba_energy[shared]) for shared in gba_energy}
    loudest, clipped = max(max(p.volumes) for p in plan), 0
    for p in plan:
        p.amplitude *= gains[p.gain] * loudest
        p.volumes = [volume / loudest for volume in p.volumes]
        # a loud note in a quiet stretch needs more than full velocity against the part's loudest volume, but the volume has room there
        excess = min(max(1.0, p.amplitude), 1 / max(max(p.volumes), 1e-9))
        p.amplitude, p.volumes = p.amplitude / excess, [volume * excess for volume in p.volumes]
        if 1 < p.amplitude < MOST_CLIPPED:
            p.amplitude, clipped = 1.0, clipped + 1
        over = 20 * math.log10(max(1.0, p.amplitude))
        assert not over, f"the level of voice {p.voice} is {over:.1f} dB too high for the note at tick {p.note.tick}"
        p.amplitude *= 10 ** (part.softer.get(p.note.tick, 0) / 20)
    if clipped:
        print(f"  {clipped} of its loudest notes come out up to {20 * math.log10(MOST_CLIPPED):.1f} dB too soft")
    return {shared: round(20 * math.log10(gain), 1) for shared, gain in gains.items()}


# --- Writing a track ----------------------------------------------------------------------------------------------------

class Op(NamedTuple):
    tick: int           # GBA tick
    order: int
    data: bytes
    label: bool = False  # the loop label sits where this operation's bytes start


@dataclass
class State:
    """The settings the track's commands have made so far."""
    volume: int
    voice: int
    tune: int
    pan: int
    lfo: tuple
    bend_range: int
    bend: int = CENTER

    def all_commands(self):
        return bytes([KEYSH, 0, VOL, self.volume, BENDR, self.bend_range, MODT, 0, VOICE, self.voice, TUNE, self.tune,
                      PAN, self.pan, LFOS, self.lfo[0], LFODL, self.lfo[1], MOD, self.lfo[2], BEND, CENTER])

    def change_to(self, new):
        """The commands for the settings that `new` has different."""
        commands = bytearray()
        if self.volume != new.volume:
            commands += bytes([VOL, new.volume])
        if self.voice != new.voice:
            commands += bytes([VOICE, new.voice, TUNE, new.tune])
        elif self.tune != new.tune:
            commands += bytes([TUNE, new.tune])
        if self.pan != new.pan:
            commands += bytes([PAN, new.pan])
        if self.lfo != new.lfo:
            commands += bytes([LFOS, new.lfo[0], LFODL, new.lfo[1], MOD, new.lfo[2]])
        if self.bend_range != new.bend_range:
            commands += bytes([BENDR, new.bend_range])
        if self.bend != new.bend:
            commands += bytes([BEND, new.bend])
        return commands


def wait_bytes(ticks):
    out = bytearray()
    while ticks > 0:
        step = max(i for i in range(1, 49) if CLOCKS[i] <= ticks)
        out.append(WAIT + step)
        ticks -= CLOCKS[step]
    return out


def note_bytes(key, velocity, length):
    """A note of `length` ticks, or the start of a tie."""
    if length > LONGEST_NOTE:
        return bytes([TIE, key, velocity])
    step = max(i for i in range(1, 49) if CLOCKS[i] <= length)
    extra = length - CLOCKS[step]
    return bytes([TIE + step, key, velocity, *([extra] if extra else [])])


def note_ops(start, p, next_start, state, track_volume, song):
    """(operations, new state) of a note: changed settings and the note, a tie's end, and the slides and fades under it."""
    levels = [round(track_volume * share) for share in p.volumes]
    new = State(levels[0], p.voice, p.tune, p.pans[0], p.lfo, p.bend_range or state.bend_range, p.bends[0][1])
    velocity = max(1, min(127, round(127 * p.amplitude / (track_volume / 127))))
    length = max(p.sound * song.split, math.ceil(song.tempo_at(p.note.tick) * song.split / FRAME_TEMPO))
    ops = [Op(start, NOTE, bytes(state.change_to(new)) + note_bytes(p.key, velocity, length))]
    if length > LONGEST_NOTE:
        ops.append(Op(min(start + length, song.length * song.split), TIE_END, bytes([EOT, p.key])))
    bends = [(after, bend) for after, bend in p.bends[1:] if start + after < next_start]
    pans = [(after * song.split, pan) for after, pan in changes(p.pans, PAN_STEP)]
    volumes = [(after * song.split, volume) for after, volume in changes(levels)]
    for command, steps in ((BEND, bends), (PAN, pans), (VOL, volumes)):
        ops += [Op(start + after, SLIDE, bytes([command, value])) for after, value in steps]
    new.bend = bends[-1][1] if bends else new.bend
    new.pan = pans[-1][1] if pans else new.pan
    new.volume = volumes[-1][1] if volumes else new.volume
    return ops, new


def tempo_bytes(song, tempo):
    return bytes([TEMPO, round(tempo * song.split)])


def tempo_ops(song):
    """The song's TEMPO commands. The loop starts with its own if the song ends at another tempo."""
    changes_at = {tick: tempo for tick, tempo in song.tempos.items() if tick}
    if song.loop is not None and song.tempo_at(song.loop) != song.tempo_at(song.length):
        changes_at.setdefault(song.loop, song.tempo_at(song.loop))
    first = Op(0, START, tempo_bytes(song, song.tempos[0]))
    return [first, *(Op(tick * song.split, TEMPO_CHANGE, tempo_bytes(song, tempo)) for tick, tempo in changes_at.items())]


def track_ops(song, plan, sets_tempo):
    """The operations of a converted channel, in their order. One track sets the tempo for all."""
    track_volume = min(127, math.ceil(127 * max(p.amplitude for p in plan)))  # the loudest note gets full velocity there
    onsets = sorted((tick * song.split, i) for i, p in enumerate(plan) for tick in gba_ticks(song.timeline, p.note.tick))
    first, end = plan[onsets[0][1]], song.length * song.split
    state = State(round(track_volume * first.volumes[0]), first.voice, first.tune, first.pans[0], first.lfo, first.bend_range or 12)
    ops, loop = tempo_ops(song) if sets_tempo else [], None if song.loop is None else song.loop * song.split
    if loop != 0:
        ops.append(Op(0, SETUP, state.all_commands()))  # the loop point's own setup comes later
    labeled = loop is None
    for k, (start, i) in enumerate(onsets):
        if not labeled and start >= loop:
            ops.append(Op(loop, LABEL, state.all_commands(), True))
            state.bend, labeled = CENTER, True
        next_start = onsets[k + 1][0] if k + 1 < len(onsets) else end
        added, state = note_ops(start, plan[i], next_start, state, track_volume, song)
        ops += added
    if not labeled:
        ops.append(Op(loop, LABEL, state.all_commands(), True))
    return sorted(ops, key=lambda op: (op.tick, op.order))


def write_track(song, ops, base):
    """M4A bytes of a track at the address `base`, ending in a jump to the song's loop point if it has one."""
    out, now, label = bytearray(), 0, None
    for op in ops:
        out += wait_bytes(op.tick - now)
        now = op.tick
        if op.label:
            label = base + len(out)
        out += op.data
    ending = bytes([FINE]) if song.loop is None else bytes([GOTO]) + struct.pack("<I", label)
    return bytes(out + wait_bytes(song.length * song.split - now) + ending)


def convert_song(song, gba, snes, at):
    """(bytes, address of the header among them) of a song at the address `at`: its converted tracks and its new header."""
    ram = load_snes_ram(snes, song.snes)
    head, port_tracks = gba.header(song.gba)
    material = Material(song, *decode_channels(ram, song.snes, song.rounds), Instruments(ram), gba, u32(head, 4), port_tracks)
    blob = bytearray()
    tracks = [] if song.whole else port_tracks
    for part in song.parts:
        try:
            plan = plan_part(material, part)
            gains = set_levels(plan, material, part)
            if song.whole:
                for p in plan:
                    p.fit_pitch()
            else:
                fit_like_port(plan)
        except AssertionError as err:
            sys.exit(f"song {song.gba} SNES channel {part.channel}: {err}; nothing written")
        start = at + len(blob)
        data = write_track(song, track_ops(song, plan, sets_tempo=not tracks), start)
        tracks = [*tracks, start]
        blob += data
        print(f"song {song.gba} SNES channel {part.channel}: {len(plan)} notes, {len(data)} bytes, gains {gains} dB")
    assert len(tracks) <= MAX_TRACKS
    blob += bytes(-len(blob) % 4)
    pointers = b"".join(struct.pack("<I", track) for track in tracks)
    return blob + bytes([len(tracks)]) + head[1:] + pointers, at + len(blob)


def main():
    parser = argparse.ArgumentParser(description="Convert songs, or parts of them, of MOTHER 2 on the SNES to M4A tracks.")
    parser.add_argument("snes_rom", type=Path, help="the Japanese MOTHER 2 SNES ROM (read only; the GBA songs were made from it)")
    parser.add_argument("gba_rom", type=Path, nargs="?", default=REPO / "bin" / "m12fresh.gba", help="the game built without this change")
    args = parser.parse_args()
    snes = read_snes_rom(args.snes_rom)
    gba = Gba(args.gba_rom, snes)
    blob, lines = bytearray(), []
    for song in SONGS:
        data, header = convert_song(song, gba, snes, ROM_BASE + FREE_ROM + len(blob))
        blob += data
        lines.append(f".org 0x{ROM_BASE + SONG_TABLE + 8 * song.gba:X} :: dw 0x{header:X} //song {song.gba} header")
    left = FREE_END - FREE_ROM - len(blob)
    if left < 0:
        sys.exit(f"the converted songs are {-left} bytes too long for their block; nothing written")
    (REPO / "src" / "data" / "m2-music-channels.bin").write_bytes(blob)
    head = ["// Generated by tools/make-music-channels.py; change the tool, not this file.",
            "// Songs and parts converted from the SNES's data; each song gets a new header.",
            "", f".org 0x{ROM_BASE + FREE_ROM:X} :: .incbin \"data/m2-music-channels.bin\""]
    (REPO / "src" / "m2-music-channels.asm").write_text("\n".join(head + lines) + "\n")
    print(f"{len(SONGS)} songs, {len(blob)} bytes, {left} left in the block")


if __name__ == "__main__":
    main()
