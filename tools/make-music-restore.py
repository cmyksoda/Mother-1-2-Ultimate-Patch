#!/usr/bin/env python3
"""Gives a few MOTHER 2 songs their SNES instrument envelopes and waves back, and cleans waves that the mixer distorts.

Reads tools/music-restore.tsv and writes src/m2-music-restore.asm and src/data/m2-music-restore.bin.
Run with -h for the arguments."""
import argparse
import math
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I does not look next to the script
from snes_music import (  # noqa: E402
    PITCH_LIMIT, SNES_RATE, TICK_SECONDS, Instruments, decode_blocks, decode_channels, dsp_pitch, load_snes_ram, read_snes_rom,
    sample_blocks, slide_path, triangle, vibrato_path)
from song_tracks import REPO, ROM_BASE, SONG_TABLE, VOICE, all_tracks, play, read_rows, song_header, u32  # noqa: E402

WAVE_ROM, WAVE_END = 0xD10000, 0xD80000  # unused in the game; the songs of make-music-channels.py lie behind it
MIXER_RATE = 15768            # samples per second of the GBA mixer
MIXER_LIMIT = MIXER_RATE / 2  # Hz; the mixer has no filter, so what lies above folds back down as wrong tones
PITCH_STEP = 0.003            # seconds between two pitches of a growl: how often the SNES's program gets around to it, measured on song 51
GLIDE_RATE = 2 * MIXER_RATE   # samples per second of a glide wave at its key; at the mixer's own rate the high end would get softer
NOISE_ROUNDS = 40             # rounds of a noise's loop to search for one that comes back
NOISE_BLUR = 0.1              # share of each neighbor in a sample of noise: brings its treble within 2 dB of the SNES's
TONE_SAMPLES = 64             # samples in the cycle of a tone wave: the mixer joins them with straight lines, and 32 make a buzz of their own
TONE_PITCH, TONE_RMS = 1000, 46  # Hz of a tone wave at key 60, and its loudness: both as of voice 9, the port's drone
WAVE_CHANNEL = 3              # voice type of the GBA's own wave channel, which plays past the mixer


def snes_wave(ram, inst):
    """(PCM, loop start): the sample once through, then one cycle of the loop in its steady state. A sample that ends has no loop start.

    The first pass of a loop block is decoded from the block before it, later passes from the loop's own end, so they differ."""
    start, loop, blocks, loop_blocks = sample_blocks(ram, inst)
    first = decode_blocks(ram, start, loop, blocks)
    if not loop_blocks:
        return first, None
    steady = decode_blocks(ram, start, loop, blocks + 8 * loop_blocks)[-16 * loop_blocks:]
    return first + steady, len(first)


def gaussian_weights():
    """The weights of the DSP's interpolation: for each of 256 places between two samples, those of the four around it.

    They come from the formula behind its table."""
    def bell(k):
        window = 1 + 0.5 * (math.cos(2 * math.pi * k / 1023) - 1) + 0.08 * (math.cos(4 * math.pi * k / 1023) - 1)
        return math.sin(1.28 * math.pi * k / 1024) * window / k

    table = [bell(511.5 - n) for n in range(512)]
    places = [[table[255 - i], table[511 - i], table[256 + i], table[i]] for i in range(256)]
    return [[weight / sum(place) for weight in place] for place in places]


def soft_wave(pcm, times):
    """A sample as the SNES plays it, `times` as finely."""
    places = gaussian_weights()[::256 // times]
    around = zip([0, *pcm], pcm, [*pcm[1:], 0], [*pcm[2:], 0, 0])
    return [sum(w * s for w, s in zip(place, four)) for four in around for place in places]


def snes_noise(ram, inst):
    """(PCM, loop start) of a sample whose loop overflows the decoder, so that it never settles but goes in circles of several rounds."""
    start, loop, blocks, loop_blocks = sample_blocks(ram, inst)
    assert loop_blocks, "the SNES sample does not loop"
    size, lead = 16 * loop_blocks, 16 * (blocks - loop_blocks)
    pcm = decode_blocks(ram, start, loop, blocks + NOISE_ROUNDS * loop_blocks)
    rounds = [pcm[at:at + size] for at in range(lead, len(pcm), size)]
    again = next((n for n, later in enumerate(rounds) if later in rounds[:n]), None)
    assert again, f"the loop of SNES instrument {inst} doesn't come back within {NOISE_ROUNDS} rounds"
    pcm, loop_start = pcm[:lead + again * size], lead + rounds.index(rounds[again]) * size
    # the SNES reads a wave with a softer interpolation than the GBA's mixer
    around = zip([0, *pcm], pcm, [*pcm[1:], pcm[loop_start]])
    return [round(NOISE_BLUR * (before + after) + (1 - 2 * NOISE_BLUR) * here) for before, here, after in around], loop_start


def read_wave(rom, address):
    """(samples, loop start or None, rate in Hz at key 60) of a direct-sound wave in the ROM."""
    _, status, rate, loop_start, size = struct.unpack_from("<HHIII", rom, address)
    samples = struct.unpack_from(f"{size}b", rom, address + 16)
    return samples, loop_start if status & 0x4000 else None, rate / 1024


def band_pass(low, high):
    """An odd number of filter weights that keep what lies between two frequencies, given as shares of the sampling rate."""
    reach = round(8 / high)

    def low_pass(cutoff, i):
        return 2 * cutoff if i == 0 else math.sin(2 * math.pi * cutoff * i) / (math.pi * i)

    def blackman(i):
        turn = math.pi * i / (reach + 1)
        return 0.42 + 0.5 * math.cos(turn) + 0.08 * math.cos(2 * turn)

    return [(low_pass(high, i) - low_pass(low, i)) * blackman(i) for i in range(-reach, reach + 1)]


def clean_wave(samples, loop_start, low, high):
    """(filtered samples, loop start): a loop comes out once more behind the wave, where the filter sees nothing but the loop."""
    weights = band_pass(low, high)
    reach = len(weights) // 2
    if loop_start is None:
        size, following = len(samples), [0] * reach
    else:
        loop = samples[loop_start:]
        size = len(samples) + len(loop)
        following = [loop[i % len(loop)] for i in range(len(loop) + reach)]
    padded = [0] * reach + [*samples] + following
    cleaned = [sum(w * x for w, x in zip(weights, padded[i:i + len(weights)])) for i in range(size)]
    return cleaned, None if loop_start is None else len(samples)


def play_wave(pcm, loop_start, pitches, rate):
    """Samples at `rate` of a looping wave, which each of them reads on at its own pitch, in samples per second."""
    position = 0.0
    for pitch in pitches:
        index, share = int(position), position % 1
        here, there = pcm[index], pcm[index + 1] if index + 1 < len(pcm) else pcm[loop_start]
        yield here + (there - here) * share
        position += pitch / rate
        while position >= len(pcm):
            position -= len(pcm) - loop_start


def glide_wave(pcm, loop_start, pitch, semitones, seconds, rate, depth=0, speed=0):
    """A looping SNES wave that starts at `pitch` samples per second and slides evenly by `semitones`.

    A vibrato of `depth` semitones, `speed` times a second, goes over the slide."""
    size = round(seconds * rate)
    release = round(0.008 * rate)  # the SNES fades a released note out in 8 ms
    offsets = [semitones * min(1, i / size) + depth * triangle(speed * i / rate) for i in range(size + release)]
    samples = play_wave(pcm, loop_start, [pitch * 2 ** (offset / 12) for offset in offsets], rate)
    return [sample * min(1, (size + release - i) / release) for i, sample in enumerate(samples)]


def growl_wave(pcm, loop_start, note, mult, ticks, tick_seconds):
    """A looping SNES wave under a note's slide and vibrato, as the sound program moves its pitch between two ticks too."""
    steps = round(tick_seconds / PITCH_STEP)
    offsets = map(sum, zip(slide_path(note, ticks, steps), vibrato_path(note, ticks, steps)))
    pitches = [dsp_pitch(note.key + note.tune / 256 + offset, mult) % PITCH_LIMIT / 0x1000 * SNES_RATE for offset in offsets]
    step_samples = tick_seconds / steps * MIXER_RATE
    held = [pitches[int(i / step_samples)] for i in range(int(len(pitches) * step_samples))]
    return list(play_wave(pcm, loop_start, held, MIXER_RATE))


def wave_channel_sine(top):
    """The wave channel's 32 samples of 4 bits: two cycles of a sine between 0 and `top`, so that a note sounds at its key."""
    samples = [round((1 - math.cos(math.pi * (i + 0.5) / 8) / math.cos(math.pi / 16)) * top / 2) for i in range(32)]
    return bytes(16 * first + second for first, second in zip(samples[::2], samples[1::2]))


def tone_wave(levels):
    """One cycle of a tone from the levels of its harmonics in dB."""
    shares = [10 ** (level / 20) for level in levels]
    scale = TONE_RMS / math.sqrt(sum(share ** 2 for share in shares) / 2)
    return [sum(scale * share * math.sin(2 * math.pi * harmonic * i / TONE_SAMPLES) for harmonic, share in enumerate(shares, 1))
            for i in range(TONE_SAMPLES)]


def gba_wave(pcm, loop_start, rate_hz, peak=127.0):
    """8-bit direct-sound wave scaled to a peak, full range if not told otherwise: type 0, loop flag 0x4000, rate in 1/1024 Hz, loop start, size, samples.

    One more sample stands behind the last, because the mixer glides to it: the loop's first, or silence."""
    looping = loop_start is not None
    after = pcm[loop_start] if looping else 0
    scale = peak / max(abs(s) for s in pcm)
    data = bytes(max(-128, min(127, round(s * scale))) & 0xFF for s in [*pcm, after])
    body = struct.pack("<HHIII", 0, 0x4000 * looping, round(rate_hz * 1024), loop_start or 0, len(pcm)) + data
    return body + bytes(-len(body) % 4)


def keyed_voices():
    """(song, voice) of every voice that music-keys.tsv gives a new key."""
    keyed = set()
    read_rows("music-keys.tsv", lambda _label, song, _track, voice, *_: keyed.add((int(song), int(voice))))
    return keyed


def main():
    parser = argparse.ArgumentParser(description="Envelope and wave fixes for MOTHER 2 songs, from music-restore.tsv.")
    parser.add_argument("snes_rom", type=Path,
                        help="the Japanese MOTHER 2 SNES ROM (read only; the GBA songs were made from it)")
    parser.add_argument("gba_rom", type=Path, nargs="?", default=REPO / "bin" / "m12fresh.gba",
                        help="the game built without this change")
    args = parser.parse_args()
    snes = read_snes_rom(args.snes_rom)
    rom = args.gba_rom.read_bytes()
    tracks = all_tracks(rom)
    keyed = keyed_voices()
    waves, lines = bytearray(), []

    def write(at, kind, values, song, change):
        lines.append(f".org 0x{ROM_BASE + at:X} :: {kind} {values} //song {song} {change}")

    def voicegroup(song):
        return u32(rom, song_header(rom, song) + 4) - ROM_BASE

    group_ends = {voicegroup(song) for song, _ in tracks} | {SONG_TABLE}  # a group ends where the next one or the song table starts
    played = {voicegroup(song) + 12 * token.args[0]
              for (song, _), start in tracks.items() for _, token in play(rom, start) if token.cmd == VOICE}
    changed, originals = set(), set()  # voice records: changed by any row, copied by copy rows
    copies = set()  # voice records made by copy rows
    rewired = set()  # voice records that get another wave
    tones = {}  # levels of a tone row -> address of its wave

    def voice_record(song, voice):
        """Offset of a 12-byte voice record: type, key, length, pan, wave pointer, attack, decay, sustain, release."""
        group = voicegroup(song)
        voices = (min(end for end in group_ends if end > group) - group) // 12
        assert 0 <= voice < voices, f"the song has no voice {voice}, its voices go from 0 to {voices - 1}"
        return group + 12 * voice

    def rewire(song, voice):
        """Offset of the voice record that a row gives another wave."""
        record = voice_record(song, int(voice))
        assert record not in rewired, f"another row gives voice {voice} a wave already"
        rewired.add(record)
        return record

    def check_plays_wave(song, voice):
        kind = rom[voice_record(song, int(voice))]
        assert not kind & 0xC7, f"voice {voice} doesn't play a wave, it is of type {kind}"

    def add_wave(song, voice, pcm, loop_start, rate_hz, change):
        check_plays_wave(song, voice)
        write(rewire(song, voice) + 4, "dw", f"0x{ROM_BASE + WAVE_ROM + len(waves):X}", song, f"voice {voice}: {change}")
        waves.extend(gba_wave(pcm, loop_start, rate_hz))

    def envelope(song, voice, attack, decay, sustain, release, _why):
        record = voice_record(song, int(voice))
        assert record not in changed, f"another row changes voice {voice} already"
        changed.add(record)
        old, new = [*rom[record + 8:record + 12]], [int(attack), int(decay), int(sustain), int(release)]
        assert all(0 <= value <= 255 for value in new), "the envelope's values go from 0 to 255"
        write(record + 8, ".byte", ",".join(map(str, new)), song, f"voice {voice} attack/decay/sustain/release {old} -> {new}")

    def copy(song, voice, source, *envelope_and_why):
        at, original = rewire(song, voice), voice_record(song, int(source))
        assert at not in played, f"a song plays voice {voice}, so it can't become a copy"
        originals.add(original)
        copies.add(at)
        assert not originals & copies, "a copy can't be copied itself"
        write(at, ".byte", ",".join(map(str, rom[original:original + 8])), song, f"voice {voice} becomes a copy of voice {source}")
        envelope(song, voice, *envelope_and_why)

    def check_not_keyed(song, voice):
        assert (song, int(voice)) not in keyed, "music-keys.tsv has a row for this voice, measured on its old wave"

    def wave(song, voice, instrument, rate, *envelope_and_why):
        check_not_keyed(song, voice)
        pcm, loop_start = snes_wave(load_snes_ram(snes, song), int(instrument))
        loop = "no loop" if loop_start is None else f"loop from {loop_start}"
        add_wave(song, voice, pcm, loop_start, float(rate),
                 f"SNES instrument {instrument}, {len(pcm)} samples, {loop}, {float(rate):.0f} Hz")
        envelope(song, voice, *envelope_and_why)

    def soft(song, voice, instrument, times, *envelope_and_why):
        times = int(times)
        assert times in (2, 4, 8), "a soft wave has 2, 4 or 8 samples for each of the SNES's"
        check_not_keyed(song, voice)
        pcm = Instruments(load_snes_ram(snes, song))[int(instrument)].pcm
        add_wave(song, voice, soft_wave(pcm, times), None, SNES_RATE * times,
                 f"SNES instrument {instrument}, {len(pcm)} samples as the SNES interpolates them, {times} for each, no loop")
        envelope(song, voice, *envelope_and_why)

    def noise(song, voice, instrument, *envelope_and_why):
        check_not_keyed(song, voice)
        pcm, loop_start = snes_noise(load_snes_ram(snes, song), int(instrument))
        add_wave(song, voice, pcm, loop_start, SNES_RATE, f"SNES noise instrument {instrument}, {len(pcm)} samples, loop from {loop_start}")
        envelope(song, voice, *envelope_and_why)

    def clean(song, voice, source, key, low, _why):
        key, low = int(key), int(low)
        assert 0 <= key <= 127, "a key goes from 0 to 127"
        assert 0 <= low < MIXER_LIMIT, f"the lowest frequency goes from 0 to {MIXER_LIMIT:.0f} Hz"
        check_plays_wave(song, source)
        samples, loop_start, rate = read_wave(rom, u32(rom, voice_record(song, int(source)) + 4) - ROM_BASE)
        reading = rate * 2 ** ((key - 60) / 12)  # samples per second
        assert reading > MIXER_RATE, f"at key {key} the mixer reads the wave slowly enough, nothing folds back"
        samples, loop_start = clean_wave(samples, loop_start, low / reading, MIXER_LIMIT / reading)
        add_wave(song, voice, samples, loop_start, rate,
                 f"the wave of voice {source}, {low} to {MIXER_LIMIT:.0f} Hz at key {key}, {len(samples)} samples")

    def record_note(song, voice, instrument, key, note, semitones, milliseconds, rate, vibrato=(), text=""):
        instrument, key, note, semitones, milliseconds = int(instrument), int(key), int(note), float(semitones), int(milliseconds)
        assert 0 <= key <= 127, "a key goes from 0 to 127"
        assert 0 <= note <= 71, "SNES notes go from 0 to 71"
        assert 1 <= milliseconds <= 1000, "the note lasts 1 to 1000 ms"
        ram = load_snes_ram(snes, song)
        pcm, loop_start = snes_wave(ram, instrument)
        assert loop_start is not None, "the SNES sample does not loop"
        pitch = dsp_pitch(note, Instruments(ram)[instrument].mult) / 0x1000 * SNES_RATE
        samples = glide_wave(pcm, loop_start, pitch, semitones, milliseconds / 1000, rate, *vibrato)
        add_wave(song, voice, samples, None, rate * 2 ** ((60 - key) / 12),
                 f"SNES instrument {instrument}, note {note} sliding by {semitones:g} semitones in {milliseconds} ms{text} at key {key}, {len(samples)} samples")

    def glide(song, voice, instrument, key, note, semitones, milliseconds, _why):
        record_note(song, voice, instrument, key, note, semitones, milliseconds, GLIDE_RATE)

    def warble(song, voice, instrument, key, note, semitones, milliseconds, depth, speed, _why):
        depth, speed = float(depth), float(speed)
        assert 0 < depth <= 24, "the vibrato goes up to 24 semitones up and down"
        assert 0 < speed <= 50, "the vibrato goes up to 50 times a second"
        record_note(song, voice, instrument, key, note, semitones, milliseconds, MIXER_RATE, (depth, speed),
                    f", {depth:g} semitones up and down {speed:g} times a second")

    def growl(song, voice, channel, tick, ticks, tempo, *envelope_and_why):
        channel, tick, ticks = int(channel), int(tick), int(ticks)
        ram = load_snes_ram(snes, song)
        note = next((n for n in decode_channels(ram, song)[0][channel] if n.tick == tick and n.kind == "note"), None)
        assert note and note.vib, "there is no note with a vibrato"
        pcm, loop_start = snes_wave(ram, note.inst)
        assert loop_start is not None, "the SNES sample does not loop"
        samples = growl_wave(pcm, loop_start, note, Instruments(ram)[note.inst].mult, ticks, TICK_SECONDS / int(tempo))
        add_wave(song, voice, samples, None, MIXER_RATE, f"the note at tick {tick} of SNES channel {channel}, {len(samples)} samples")
        envelope(song, voice, *envelope_and_why)

    def sine(song, voice, top, milliseconds, *why):
        top, length = int(top), round(int(milliseconds) * 256 / 1000)
        assert 1 <= top <= 15, "the highest sample goes from 1 to 15"
        assert 1 <= length <= 255, "the channel can end a note after 2 to 997 ms"
        record = rewire(song, voice)
        assert record not in played, f"a song plays voice {voice}, so it can't move to the wave channel"
        write(record, ".byte", f"{WAVE_CHANNEL},60,{256 - length},0", song, f"voice {voice} moves to the wave channel, notes end after {milliseconds} ms at most")
        write(record + 4, "dw", f"0x{ROM_BASE + WAVE_ROM + len(waves):X}", song, f"voice {voice}: two cycles of a sine from 0 to {top}")
        waves.extend(wave_channel_sine(top))
        envelope(song, voice, 0, 0, 15, 0, *why)

    def tone(song, voice, levels, *envelope_and_why):
        levels = tuple(map(float, levels.split()))
        assert 1 <= len(levels) < TONE_SAMPLES / 2, f"a tone has 1 to {TONE_SAMPLES // 2 - 1} harmonics"
        record = rewire(song, voice)
        assert record not in played, f"a song plays voice {voice}, so it can't become a tone"
        if levels not in tones:
            tones[levels] = ROM_BASE + WAVE_ROM + len(waves)
            cycle = tone_wave(levels)
            waves.extend(gba_wave(cycle, 0, TONE_SAMPLES * TONE_PITCH, max(map(abs, cycle))))
        write(record, ".byte", "0,60,0,0", song, f"voice {voice} becomes a tone")
        write(record + 4, "dw", f"0x{tones[levels]:X}", song, f"voice {voice}: harmonics of {', '.join(f'{level:g}' for level in levels)} dB")
        envelope(song, voice, *envelope_and_why)

    kinds = {"envelope": envelope, "copy": copy, "wave": wave, "soft": soft, "noise": noise, "clean": clean, "glide": glide,
             "warble": warble, "growl": growl, "sine": sine, "tone": tone}

    def restore_row(_label, kind, song, *columns):
        assert (int(song), 0) in tracks, "there is no such song"
        kinds[kind](int(song), *columns)
        over = WAVE_ROM + len(waves) - WAVE_END
        assert over <= 0, f"the block for waves is full, this row's wave is {over} bytes too long"

    read_rows("music-restore.tsv", restore_row, song_column=1)
    if waves:
        lines.insert(0, f".org 0x{ROM_BASE + WAVE_ROM:X} :: .incbin \"data/m2-music-restore.bin\"")
    (REPO / "src" / "data" / "m2-music-restore.bin").write_bytes(waves)
    header = ["// Generated by tools/make-music-restore.py from tools/music-restore.tsv; change those, not this file.",
              "// Tempo, envelope and wave fixes measured against the real SNES.", ""]
    (REPO / "src" / "m2-music-restore.asm").write_text("\n".join(header + lines) + "\n")
    print(f"{len(lines)} lines, {len(waves)} bytes of wave data, {WAVE_END - WAVE_ROM - len(waves)} left in the block")


if __name__ == "__main__":
    main()
