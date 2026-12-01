# MOTHER 1+2 Ultimate Patch

An English patch for MOTHER 1+2, the Japan-exclusive 2003 Game Boy Advance release of MOTHER and MOTHER 2. This patch also aims to fix many of the bugs present in the original GBA release to make MOTHER 2 a more pleasant experience.

MOTHER 2 builds on jeffman's [MOTHER 2 GBA translation](https://github.com/jeffman/Mother2GbaTranslation), made with Lorenzooone, PhoenixBound, and many contributors. MOTHER 1 builds on Tomato's 2011 [MOTHER 1+2 fan translation](http://mother12.earthboundcentral.com/), which fully translated the first game.

> [!NOTE]
> This is a work in progress. There's no release yet.

## Why This Patch?

The two original patches weren't made to work together. A large amount of data overlaps when the two patches are used on the same ROM. This project builds MOTHER 2 from jeffman's source, then adds the MOTHER 1 part of Tomato's patch and one menu both games share. In testing, MOTHER 1 behaves like Tomato's patch and MOTHER 2 like jeffman's nightly build.

## Editions

- **EarthBound**:
  - MOTHER 1 uses the official EarthBound Beginnings script, with Tomato's text in spots where the Beginnings script is missing anything.
  - MOTHER 2 uses EarthBound's English script and branding. 
- **MOTHER**:
  - Tomato's MOTHER 1.
  - MOTHER 2 also uses the English script, but strips its branding: the title screen shows MOTHER 2 with the English subtitle "GIYGAS / STRIKES BACK!" in place of the Japanese one, and its original cartridge art. 13 script lines that said "EarthBound" now say "MOTHER 2".

## Progress

- Fixes for the open issues of jeffman's translation are in progress. Fixed so far:
  - The coffee and tea scenes have EarthBound's line spacing and scroll speed ([#104](https://github.com/jeffman/Mother2GbaTranslation/issues/104)).
  - Twoson's Chaos Theater marquee reads RUNAWAY FIVE, like EarthBound ([#94](https://github.com/jeffman/Mother2GbaTranslation/issues/94)). The theater photo in the ending credits and the lettering on the Runaway Five's bus show it too.
  - Battle menus no longer flash half-drawn or mixed text ([#83](https://github.com/jeffman/Mother2GbaTranslation/issues/83), [#151](https://github.com/jeffman/Mother2GbaTranslation/issues/151)).
  - Choosing an item's target in battle plays the select sound once ([#124](https://github.com/jeffman/Mother2GbaTranslation/issues/124)), and the targeting screen looks like EarthBound's, without the item name window ([#152](https://github.com/jeffman/Mother2GbaTranslation/issues/152), in part).
  - Guns can't SMAAAASH, as in EarthBound ([#159](https://github.com/jeffman/Mother2GbaTranslation/issues/159)). The GBA game treated Shoot as Bash.
- Fixes for bugs that the GBA port added are in progress too. Fixed so far:
  - Enemies no longer get the party's minimum Guts of 25 when rolling for SMAAAASH.
  - Paula's Speed growth, stray values on the Coin of slumber and the Slime generator, and the Moon beam gun's price (4425, now 4450) match the Super Famicom game again.
- MOTHER 2's music mixes at 15768 Hz instead of 10512 Hz, so it sounds less muffled.
- In MOTHER 1, the Goods-Keepers' lines fit their small window in both editions.
- In MOTHER 2, the EarthBound edition uses EarthBound's versions of graphics that the translation left as in the Japanese game. Hospital signs and the nurses' caps lose their red crosses, signs read SHOP, CAFE, DEPT STORE, and ATM, and the town maps say HOSPITAL and SHOP.
- Both editions get the sign spellings THREED, MONOTOLI, and TOPOLLA (the names the shared English script uses), the town maps' THREED and SCARABA banners, the Runaway Five's banner in the Chaos Theater's stage room, and the Runaway Five's sprites.
- Next: stereo music for MOTHER 2, fixes for its instruments and tuning, and a few more of EarthBound's signs, such as the Fourside department store's DRUG & TOOL sign.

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
- **MOTHER 1 translation:** Tomato, with hacking help from Jeffman.
- **EarthBound and EarthBound Beginnings scripts:** Nintendo's official English releases.

## License

The MOTHER 1+2 Ultimate Patch is free software under the [MIT License](LICENSE), like the MOTHER 2 translation it builds on.

The MOTHER 1+2 Ultimate Patch isn't affiliated with Nintendo.

---

*This project was made with AI assistance. For more information, see [my AI usage statement](https://github.com/cmyksoda/cmyksoda/blob/main/AI_USAGE.md).*
