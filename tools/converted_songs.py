"""The MOTHER 2 songs that make-music-channels.py converts from the SNES's data: whole, or only the parts that the GBA port left out.

Voices are the numbers of the GBA song's own voicegroup. Many of them exist only through rows of music-restore.tsv, which the
converter reads too. Levels were fitted so that each part has the same share of the mix as on the SNES."""
from dataclasses import dataclass, field


@dataclass
class Part:
    channel: int  # SNES channel to convert

    # SNES instrument -> GBA voice. None: the instrument is silent. A tuple of voices with glide rows: the one that slides most like a note
    # plays it
    voices: dict

    # dB, the energy of its notes against the SNES's, if it isn't the song's: a number, or {voice: dB}
    level: float | dict = None

    # tick of a note -> dB, for the notes that would overflow the mixer together with other parts
    softer: dict = field(default_factory=dict)

    # tick of a note -> voice of the growl row that holds it, slide and vibrato included
    recorded: dict = field(default_factory=dict)

    # in a song that keeps the port's tracks: the (GBA track, SNES channel) pairs that this part has to match in level
    ref: list = ()

    # a copy of a track the port kept: take that track's pitch so the pair stays in tune
    echo: bool = False


@dataclass
class Song:
    gba: int
    tempo: float | dict  # M4A TEMPO for the ticks of the SNES, 2.45 times its own: a number, or {tick: TEMPO} if it changes
    length: int    # in ticks
    loop: int      # tick the tracks jump back to, or None if the song ends
    parts: list
    snes: int = None  # number of the SNES song, if it's another one

    # dB, for a whole song: the energy of its notes against the SNES's. Without it the port's own tracks stay
    level: float = None

    # (SNES start, SNES end, GBA start) of each stretch, if the GBA plays them at other ticks
    timeline: list = None

    # how often the SNES's loop is written out: a second round for a song that sounds different from then on
    rounds: int = 1

    # GBA ticks for each SNES tick: more of them let slides and vibratos move in smaller steps. Rows of the tables count the GBA's
    split: int = 1

    # voices whose SNES sample the port cut shorter, so that its length can't be checked
    cut: tuple = ()

    # voices whose notes end a tick early, because they click when they stop together with another part or as fast as on the SNES
    early: tuple = ()

    # ticks between a note and the next one, at least. The SNES leaves 2; 0 keeps the timing of parts that were converted before that was known
    gap: int = 2

    def __post_init__(self):
        self.snes = self.snes or self.gba
        self.timeline = self.timeline or [(0, self.length, 0)]
        self.tempos = self.tempo if isinstance(self.tempo, dict) else {0: self.tempo}

    @property
    def whole(self):
        return self.level is not None

    def tempo_at(self, tick):
        return self.tempos[max(change for change in self.tempos if change <= tick)]

    def tick_seconds(self, tick):
        """Length of an SNES tick: the tempo is half the beats per minute, 24 ticks a beat."""
        return 60 / (48 * self.tempo_at(tick))


PORT_PAIRS_125 = [(2, 3), (4, 5), (3, 4)]  # the three melodic tracks the port kept in song 125
PORT_PAIRS_151 = [(3, 4), (4, 1), (5, 7)]  # the three tracks of song 151 with notes of their own (the other three are ties)

SONGS = [
    Song(125, tempo=45, length=4752, loop=0, timeline=[(0, 2376, 0), (0, 2376, 2380)], gap=0, parts=[
        Part(2, {10: 10}, ref=PORT_PAIRS_125), Part(6, {10: 10}, ref=PORT_PAIRS_125)]),
    Song(144, tempo=75, length=2400, loop=1632, timeline=[(2, 1634, 0), (1634, 2018, 1632), (1634, 2018, 2016)], gap=0, parts=[
        Part(7, {31: 31}, ref=[(1, 0)], echo=True)]),
    Song(101, tempo=50, length=1596, loop=0, timeline=[(0, 1191, 0), (807, 1191, 1191), (1191, 1206, 1575)], gap=0, parts=[
        Part(3, {11: 11, 8: 8}, ref=[(2, 2), (4, 5)]), Part(7, {8: 8}, ref=[(2, 2), (4, 5)])]),
    # the SNES song ends at 960; its last 384 ticks play again to fill 1344
    Song(151, tempo=46, length=1344, loop=0, timeline=[(0, 960, 0), (576, 960, 960)], gap=0, parts=[
        Part(5, {11: 11}, ref=PORT_PAIRS_151), Part(6, {11: 11}, ref=PORT_PAIRS_151)]),

    Song(58, tempo=75, length=1920, loop=0, gap=0, parts=[
        Part(6, {27: 33}, ref=[(3, 3)], echo=True), Part(7, {31: 31}, ref=[(1, 0)], echo=True)]),
]
