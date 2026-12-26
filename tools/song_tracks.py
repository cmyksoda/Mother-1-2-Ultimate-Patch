"""MOTHER 2's song tracks, read the way the game's music engine reads them, and the tables of fixes for them.

Shared by the make-music tools. tools/music-tables.md says what each table does."""
import struct
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROM_BASE = 0x8000000
SONG_TABLE = 0x10B530  # 8-byte entries: header pointer, two player numbers
SONGS = 451            # entries of the song table

# ticks of the wait commands, which start at WAIT
CLOCKS = [*range(25), 28, 30, 32, 36, 40, 42, 44, 48, 52, 54, 56, 60, 64, 66, 68, 72, 76, 78, 80, 84, 88, 90, 92, 96]
WAIT = 0x80
FINE, GOTO, PATT, PEND, REPT = range(0xB1, 0xB6)
MEMACC = 0xB9
PRIO, TEMPO, KEYSH, VOICE, VOL, PAN, BEND, BENDR, LFOS, LFODL, MOD, MODT = range(0xBA, 0xC6)
TUNE = 0xC8
XCMD, EOT, TIE = 0xCD, 0xCE, 0xCF  # everything from TIE on starts a note
ONE_ARG = {*range(PRIO, MODT + 1), TUNE}
NOTE_ARG_LIMITS = (0x80, 0x80, 0x04)  # key, velocity, extra gate time


@dataclass
class Token:
    """One command of a track."""
    off: int            # offset from the track start
    cmd: int
    implicit: bool      # the command byte is left out (running status)
    args: list = field(default_factory=list)
    target: int = None  # address of a GOTO / PATT / REPT

    @property
    def args_off(self):
        return self.off if self.implicit else self.off + 1


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def signed(byte):
    return byte - 256 if byte >= 128 else byte


def song_header(rom, song):
    return u32(rom, SONG_TABLE + 8 * song) - ROM_BASE


def all_tracks(rom):
    """{(song, track): offset} of every track of every song."""
    tracks = {}
    for song in range(SONGS):
        header = song_header(rom, song)
        if 0 <= header < len(rom) - 8 and rom[header] <= 16:
            for track in range(rom[header]):
                tracks[song, track] = u32(rom, header + 8 + 4 * track) - ROM_BASE
    return tracks


def read_token(data, start, position, status):
    """The command at `position` of the track at `start`, and the position after it."""
    implicit = data[position] < 0x80
    assert not implicit or status is not None, "data byte before any command at %#x" % position
    token = Token(position - start, status if implicit else data[position], implicit)
    p, cmd = start + token.args_off, token.cmd
    if cmd in (GOTO, PATT):
        token.target = u32(data, p)
        return token, p + 4
    if cmd == REPT:
        token.args, token.target = [data[p]], u32(data, p + 1)
        return token, p + 5
    if cmd >= TIE:
        while len(token.args) < 3 and data[p + len(token.args)] < NOTE_ARG_LIMITS[len(token.args)]:
            token.args.append(data[p + len(token.args)])
    elif cmd == EOT:
        token.args = [data[p]] if data[p] < 0x80 else []
    elif cmd in ONE_ARG:
        token.args = [data[p]]
    elif cmd == XCMD:
        token.args = list(data[p:p + 2])
    elif cmd == MEMACC:
        token.args = list(data[p:p + 3])
    else:
        assert cmd in (FINE, PEND) or WAIT <= cmd < FINE, "unknown command %#x at %#x" % (cmd, position)
    return token, p + len(token.args)


def play(data, start, limit=None):
    """Run a track like the engine; yields (tick, command) for each command it runs, jumps and waits included.

    Without a limit it stops at the first GOTO; with one it keeps looping until that tick."""
    tick, position, status, calls, repeats = 0, start, None, [], {}
    while limit is None or tick < limit:
        token, after = read_token(data, start, position, status)
        yield tick, token
        if token.cmd >= VOICE:
            status = token.cmd
        jump = token.target is not None
        if WAIT <= token.cmd < FINE:
            tick += CLOCKS[token.cmd - WAIT]
        elif token.cmd == FINE or token.cmd == GOTO and limit is None:
            return
        elif token.cmd == PATT:
            calls.append(after)
        elif token.cmd == PEND and calls:
            after = calls.pop()
        elif token.cmd == REPT:
            repeats[position] = repeats.get(position, 0) + 1
            jump = token.args[0] == 0 or repeats[position] < token.args[0]
            if not jump:
                del repeats[position]
        position = token.target - ROM_BASE if jump else after


def read_rows(table, parse, song_column=0):
    """Call parse(label, *columns) for every row of a table in tools/, once for each song of a row like "45,133".

    The label names the row in messages. A row that makes no sense stops the tool."""
    for number, line in enumerate((REPO / "tools" / table).read_text().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        label = 'tools/%s line %d "%s"' % (table, number, textwrap.shorten(line, 60, placeholder=" ..."))
        columns = line.split("\t")
        try:
            for song in columns[song_column].split(","):
                parse(label, *columns[:song_column], song, *columns[song_column + 1:])
        except (IndexError, KeyError, TypeError, ValueError):
            sys.exit(label + " cannot be read; tabs separate its columns, and the top of the table lists them")
        except AssertionError as err:
            sys.exit("%s: %s" % (label, err))
