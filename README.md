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

- Fixes for the open issues of jeffman's translation are in progress. The coffee and tea scenes already have EarthBound's line spacing and scroll speed ([#104](https://github.com/jeffman/Mother2GbaTranslation/issues/104)).
- Fixing bugs that the GBA port added comes next. 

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
