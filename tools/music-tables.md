# The music tables

MOTHER 2's songs were ported from the SNES to the GBA, and some came out off key, out of balance or without their slides and vibrato. These tables hold the fixes, one per row, measured against the SNES game or chosen by ear next to it.

| To change | Table | Rows |
|---|---|---|
| the key or tuning of a voice, for all its notes in a track | `music-keys.tsv` | |
| the key, tuning, velocity or length of some of a voice's notes | `music-notes.tsv` | `SHIFT`, `VELOCITY`, `LENGTH` |
| what a track does while it plays: slides, vibrato, fades, a new value at some tick, missing notes, a later or shorter loop | `music-commands.tsv` | `SLIDE`, `NOTE`, `LOOP`, `RETURN`, and the engine's commands by name |
| how loud a track is, which side it plays on, or a song's reverb | `music-mix.tsv` | `scale`, `mirror`, `reverb` |
| a song's tempo, or an instrument's envelope or wave | `music-restore.tsv` | `tempo`, `envelope`, `copy`, `wave`, `clean`, `glide`, `sine` |

The first four are read by `make-music-tracks.py`, the last one by `make-music-restore.py`. Whole parts that the port left out come from `make-music-channels.py`, which has no table. The tables reach those parts too, as the last tracks of their songs; when that tool changes, run it first.

## Rules for all tables

- Tabs separate the columns, and the last column says why the row is there. The top of each table lists its columns.
- Songs, tracks and voices have the numbers the GBA game uses. A row for the songs `45,133` counts for both.
- Ticks count from the start of the song. The first and the last tick of a row are both included.
- A row of `music-keys.tsv` moves all notes of its voice, also those that `NOTE` rows add. The rows of `music-notes.tsv` reach only the port's own notes.
- A row that can't do what it says stops the tool with a message that names its line, and nothing is written.
- To leave a fix out, delete its rows and run the tool again. Leave the song's other rows in: its `mirror` rows and its levels approved by ear are fixes of their own.

## Running the tools

Both start from the unpatched game, `bin/m12fresh.gba` (the first one also adds the parts from `src/m2-music-channels.asm`), so they can run in any order. Their output in `src/` is part of the repository.

    python3 tools/make-music-tracks.py
    python3 tools/make-music-restore.py "Mother 2 (Japan).sfc"
