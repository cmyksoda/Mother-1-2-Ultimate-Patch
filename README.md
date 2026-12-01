# MOTHER 1+2 Ultimate Patch

An English patch for MOTHER 1+2, the Japan-exclusive 2003 Game Boy Advance release of MOTHER and MOTHER 2. This patch also aims to fix many of the bugs present in the original GBA release to make MOTHER 2 a more pleasant experience.

MOTHER 2 builds on jeffman's [MOTHER 2 GBA translation](https://github.com/jeffman/Mother2GbaTranslation), made with Lorenzooone, PhoenixBound, and many contributors. MOTHER 1 builds on Tomato's 2011 [MOTHER 1+2 fan translation](http://mother12.earthboundcentral.com/), which fully translated the first game.

> [!NOTE]
> This is a work in progress. There's no release yet. Changes are tested in the mGBA emulator; nothing has been tried on a real GBA yet.

## Why This Patch?

The two original patches weren't made to work together. A large amount of data overlaps when the two patches are used on the same ROM. This project builds MOTHER 2 from jeffman's source, then adds the MOTHER 1 part of Tomato's patch and one menu both games share. With nothing else changed, MOTHER 1 behaves like Tomato's patch and MOTHER 2 like jeffman's nightly build. The changes under Progress build on that base.

## Editions

- **EarthBound**:
  - MOTHER 1 uses the official EarthBound Beginnings script, with Tomato's text in spots where the Beginnings script is missing anything.
  - MOTHER 2 uses EarthBound's English script and branding. 
- **MOTHER**:
  - Tomato's MOTHER 1.
  - MOTHER 2 uses the script and names of [MaternalBound Redux](https://github.com/ShadowOne333/MaternalBound-Redux), ShadowOne333's SNES hack, through [Masaru2's GBA port](https://github.com/Masaru2/Mother2GbaTranslation) of that script. Its names include Porky, Threek, Monotoly, Topollo, Scarabia, Brickroad, PK, and the Runaway Brothers. The title screen shows MOTHER 2 with the English subtitle "GIYGAS / STRIKES BACK!" in place of the Japanese one, and its original cartridge art.

## Progress

- Fixes for the open issues of jeffman's translation are in progress. Fixed so far:
  - The coffee and tea scenes have EarthBound's line spacing and scroll speed ([#104](https://github.com/jeffman/Mother2GbaTranslation/issues/104)).
  - In the EarthBound edition, Twoson's Chaos Theater marquee reads RUNAWAY FIVE, like EarthBound ([#94](https://github.com/jeffman/Mother2GbaTranslation/issues/94)). The theater photo in the ending credits and the lettering on the Runaway Five's bus show it too.
  - Battle menus no longer flash half-drawn or mixed text ([#83](https://github.com/jeffman/Mother2GbaTranslation/issues/83), [#151](https://github.com/jeffman/Mother2GbaTranslation/issues/151)).
  - Choosing an item's target in battle plays the select sound once ([#124](https://github.com/jeffman/Mother2GbaTranslation/issues/124)), and the targeting screen looks like EarthBound's, without the item name window ([#152](https://github.com/jeffman/Mother2GbaTranslation/issues/152), in part).
  - Guns can't SMAAAASH, as in EarthBound ([#159](https://github.com/jeffman/Mother2GbaTranslation/issues/159)). The GBA game treated Shoot as Bash.
- Fixes for bugs that the GBA port added are in progress too. Fixed so far:
  - Enemies no longer get the party's minimum Guts of 25 when rolling for SMAAAASH.
  - Paula's Speed growth, stray values on the Coin of slumber and the Slime generator, and the Moon beam gun's price (4425, now 4450) match the Super Famicom game again.
- MOTHER 2's music mixes at 15768 Hz instead of 10512 Hz, so it sounds less muffled.
- Both editions play MOTHER 2's music in stereo. During the story's iris window effect, such as in Picky's letter, it plays a mono mix, because the effect needs the DMA channel that carries the left side. The mono mix lasts about 3 to 10 seconds, except in the prayer scenes near the end, which hold the effect and stay mono throughout.
- In both editions, five MOTHER 2 songs get back parts of the SNES game's arrangement that the GBA release dropped: Snow Wood's boarding school, the boat to Scaraba (Scarabia in the MOTHER edition), the Kraken's defeat, the Runaway Dog battle, and the crickets of Onett's first night after the meteor.
- The Sound Stone's name no longer prints blank in the message when Ness touches it to his forehead, in both editions.
- In MOTHER 1, the Goods-Keepers' lines fit their small window in both editions, and the EarthBound edition's menus use EarthBound Beginnings' words, such as State, Equip, Melody, Look, and Start up.
- In MOTHER 2, the EarthBound edition uses EarthBound's versions of graphics that the translation left as in the Japanese game. Hospital signs and the nurses' caps lose their red crosses, signs read SHOP, CAFE, DEPT STORE, and ATM, and the town maps say HOSPITAL and SHOP. Fourside's department store sign reads SHOP & TOOL, with its S outlined like the other letters, and Moonside's HOTEL sign matches EarthBound's. Saturn Valley's ATM shows eyes in place of "CD". The MOTHER edition keeps "CD".
- The EarthBound edition gets the sign spellings THREED, MONOTOLI, and TOPOLLA (the names its English script uses), the town maps' THREED and SCARABA banners, the Runaway Five's banner in the Chaos Theater's stage room, and the Runaway Five's sprites.
- In MOTHER 2, the EarthBound edition no longer highlights a chosen menu option in purple, like EarthBound. The PSI name stays highlighted while you pick a target, as on the SNES.
- The MOTHER edition's MOTHER 2 now has the first phase of the MaternalBound Redux work. It comes with uncensored sprites, the MOTHER 2 gas station screen, YOU WON!, and TO BE CONTINUED. Bugs in Masaru2's port are fixed, such as wrong enemy names, misplaced page breaks, and lines too wide for the text window. The port's script comes from a November 2025 snapshot of MaternalBound Redux, so changes made to Redux since aren't in it. The plan is to match MaternalBound Redux as far as the GBA allows.
- Next: fixes for MOTHER 2's instruments and tuning, more of MaternalBound Redux in the MOTHER edition, including redrawn art (its Twoson marquee still says TONZURA BROTHERS, and its town map banner still says SCARABI), and a few more of EarthBound's graphics for the EarthBound edition.

## Building

You need Podman or Docker, an unmodified MOTHER 1+2 (Japan) ROM (SHA-1 `f27336b9c96ca2d06c34e07a61a78538deac32b3`), and an unheadered EarthBound (USA) ROM (SHA-1 `d67a8ef36ef616bc39306aa1b486e1bd3047815a`).

1. Copy them to `bin/m12fresh.gba` and `bin/eb.smc`.
2. In the repository folder, run the MOTHER 2 translation's build image. This is the tested command, with rootless Podman:
   ```sh
   podman run --rm --userns=keep-id -v "$PWD":/home/m2gba/src:Z docker.io/lorenzooone/m2gba_translation:patch_builder
   ```
   With Docker, run the image as root, the way the upstream project's CI does:
   ```sh
   docker run --rm -u root -v "$PWD":/home/m2gba/src lorenzooone/m2gba_translation:patch_builder
   ```
   For the MOTHER edition, add `-e M12_EDITION=mother` before the image name. If `out/m12.ips` doesn't appear, the container couldn't write to the folder.
3. Apply `out/m12.ips` to the MOTHER 1+2 (Japan) ROM with any IPS patcher.

## Credits

- **MOTHER 2 translation, font and tools:** jeffman, Lorenzooone, PhoenixBound, and the text contributors in [CONTRIBUTORS.txt](CONTRIBUTORS.txt).
- **MaternalBound Redux script and names:** ShadowOne333.
- **GBA port of the MaternalBound Redux script:** Masaru2.
- **MOTHER 1 translation:** Tomato, with hacking help from Jeffman.
- **EarthBound and EarthBound Beginnings scripts:** Nintendo's official English releases.

## License

The MOTHER 1+2 Ultimate Patch is free software under the [MIT License](LICENSE), like the MOTHER 2 translation it builds on.

The MOTHER 1+2 Ultimate Patch isn't affiliated with Nintendo.

---

*This project was made with AI assistance. For more information, see [my AI usage statement](https://github.com/cmyksoda/cmyksoda/blob/main/AI_USAGE.md).*
