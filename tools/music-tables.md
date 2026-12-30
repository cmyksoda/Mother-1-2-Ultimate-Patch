# The music tables

MOTHER 2's songs were ported from the SNES to the GBA, and some came out off key, out of balance or without their slides and vibrato. These tables hold the fixes, one per row, measured against the SNES game or chosen by ear next to it.

| To change | Table | Rows |
|---|---|---|
| the key or tuning of a voice, for all its notes in a track | `music-keys.tsv` | |
| the key, tuning, velocity or length of some of a voice's notes | `music-notes.tsv` | `SHIFT`, `VELOCITY`, `LENGTH` |
| the tuning of a voice, note by note as the SNES has it | `music-notes.tsv` | `PITCH` |
| what a track does while it plays: tempo, slides, vibrato, tremolo, fades, a new value at some tick, missing notes, notes that start too late, a later or shorter loop, a loop for a song that ends | `music-commands.tsv` | `SLIDE`, `NOTE`, `EARLIER`, `LOOP`, `RETURN`, `REPEAT`, and the engine's commands by name |
| how loud a track is or which side it plays on; a whole song's reverb or tuning, or finer steps for its vibratos and slides | `music-mix.tsv` | `scale`, `mirror`, `reverb`, `tune`, `ticks` |
| an instrument's envelope or wave | `music-restore.tsv` | `envelope`, `copy`, `wave`, `soft`, `noise`, `clean`, `glide`, `warble`, `growl`, `sine`, `tone` |

`music-restore.tsv` is read by `make-music-restore.py`, the others by `make-music-tracks.py`.

## Songs that come from the SNES's data

Some songs were so far off that `make-music-channels.py` converts them again from the SNES's own data, as a whole or only the parts that the port left out. `converted_songs.py` lists them: which SNES channel each track plays, which voice plays each instrument, and how loud. The tool knows the voices that `music-restore.tsv` adds or changes.

The tables reach these songs too, and a converted part is the last track of its song. So when `converted_songs.py` or a voice in `music-restore.tsv` changes, run `make-music-channels.py` first.

To add a song:

1. Write its entry in `converted_songs.py`, with a `level` of 12 for a start.
2. Give each SNES instrument a voice of the song's voicegroup that has its sample: one that is there already, or a `copy` or `wave` row in a slot that no song plays. The converter also follows `envelope`, `soft`, `noise` and `glide` rows; `recorded` in the entry says which notes play a `growl` row.
3. Take the song's rows out of the other tables. They were for the port's own tracks.
4. Run the three tools. `make-music-channels.py` names an instrument without a voice, a voice with another sample and a level that is too high.
5. Compare the song with the SNES, part by part, and set the levels. The mixer has room for sums up to 127 on each side, with sound effects on top.

## Rules for all tables

- Tabs separate the columns, and the last column says why the row is there. The top of each table lists its columns.
- Songs, tracks and voices have the numbers the GBA game uses. A row for the songs `45,133` counts for both.
- Ticks count from the start of the song. The first and the last tick of a row are both included.
- A row of `music-keys.tsv` moves all notes of its voice, also those that `NOTE` rows add. The rows of `music-notes.tsv` reach only the port's own notes, but `PITCH` rows reach all.
- A row that can't do what it says stops the tool with a message that names its line, and nothing is written.
- A song that ends on the GBA but loops on the SNES, or that waits too long before it loops, gets a `REPEAT` row, with the loop's first and last tick, in every track that plays in the loop. The tool checks that each pass starts with the same voice, volume, side and vibrato as the first one, and says which command needs a row if not.
- To leave a fix out, delete its rows and run the tool again. Leave the song's other rows in: its `mirror` rows and its levels approved by ear are fixes of their own.

## Running the tools

All three start from the unpatched game, `bin/m12fresh.gba`. Their output in `src/` is part of the repository, and each says how much room is left in its block of free ROM.

    python3 tools/make-music-channels.py "Mother 2 (Japan).sfc"
    python3 tools/make-music-tracks.py
    python3 tools/make-music-restore.py "Mother 2 (Japan).sfc"
