# Harukaze Sentai V-Force English translation

Unofficial English fan translation of **Harukaze Sentai V-Force** (はるかぜ戦隊Vフォース; PlayStation, Ving, 1996,
SLPS-00578 to SLPS-00580): the source text, assembly patches, graphics, and tools that build the 3-disc patch.

**Just want to play?** Download the release zip from [Releases](../../releases) and follow the included `README.md`.
This repository holds no copyrighted game data or pre-patched ROMs; you need your own dump of the Japanese 3-disc game.

**Found a bug?** [Report it](../../issues/new/choose): untranslated text, typos, overflow, crashes. Attaching a
PlayStation memory card save (`.mcd`) or savestate helps most.

| | |
|---|---|
| ![Title screen](docs/screenshots/01_title.png) | ![Battle dialogue](docs/screenshots/02_dialogue.png) |
| ![Animated battle](docs/screenshots/03_battle.png) | ![Map command menu](docs/screenshots/04_map.png) |

## Translation status

| Part | Status |
|---|---|
| Dialogue, briefings, character bios, glossary (all 15 stages) | Translated (1,715 in-game strings; 100% runtime text coverage) |
| Menus, units, pilots, weapons, options, system messages | Translated (custom 12px/8px proportional VWF fonts, widened menus) |
| Title logo, VING splash, HUD labels, all 6 status screen backgrounds | Translated (all 29 bitmap/tile graphics G01–G29 redrawn in English) |
| Name entry | Not applicable (game has no player name entry) |
| Voiced anime FMVs (57 movies), opening/ending songs, credits roll | Subtitled in English via runtime MDEC overlay (Japanese audio and `.STR` video files untouched; burned-in Japanese video text remains behind the overlay) |
| PS1 BIOS Memory Card icon title | Kept in Shift-JIS (required by PlayStation BIOS Memory Card Manager) |
| Leftover developer debug menus (`Select+L2` retail cheat) | Translated (original developer romaji/English tags like `SAIKYO` retained) |

**Known issues:** None blocking (see [Issues](../../issues) and [docs/bugs.md](docs/bugs.md)). The original game shares
one header (`Data Save / Memory Card 1`) on both the Load Game and Data Save screens. A small number of unclear voiced
movie lines and staff credit readings are listed in [docs/status.md](docs/status.md) for future native-speaker review.
The "Ving Best" budget re-release (`SLPS-02340..02342`) and Sega Saturn port are not supported.

## Supported base discs

The patches and build script require clean Mode 2/2352 `.bin` dumps matching `rom.sha1` (no Redump entry existed for
this title at release time):

| Disc | Serial | File | Size (bytes) | CRC32 | MD5 | SHA-1 |
|---|---|---|---:|---|---|---|
| Disc 1 | SLPS-00578 | `Harukaze Sentai V-Force (Japan) (Disc 1).bin` | 688,559,760 | `EE36B6E6` | `944cefc703d8fc16462b61f5b9f44350` | `cddeecf1258874e3e4e97a59e716c754a2400389` |
| Disc 2 | SLPS-00579 | `Harukaze Sentai V-Force (Japan) (Disc 2).bin` | 674,969,904 | `6F4ECB10` | `cf5257e98c68f5516077c4ec74831b3c` | `b77926cffdcb949165c4cbefd6ce5791ff8a004c` |
| Disc 3 | SLPS-00580 | `Harukaze Sentai V-Force (Japan) (Disc 3).bin` | 710,386,320 | `E7852712` | `bc65c5a1c1cd70841ea5e12e654d4bdb` | `09e65bd0fda9c1480f10b82df916904270377369` |

## Testing & cold-boot note

- **Tested in:** PCSX-Redux (QA fork release `qa-2`, Japanese SCPH-5500 BIOS) across all 3 discs, all 15 chapters,
  Options menus, stress saves, animated battles, FMV subtitles, and ending credits.
- **Always cold-boot** the patched discs (do not load savestates created on the unpatched Japanese discs or an older
  patch version; savestates retain old executable code and VRAM). Standard `.mcd` Memory Card saves work cleanly.

## What's here

| Path | What it is |
|---|---|
| `script/` | Every text block and timed FMV subtitle: original Japanese and English. Translation fixes go here. |
| `asm/` | MIPS R3000 assembly hooks (`vforce_en.asm`: VWF renderer, Region 2 expansion, widened menus, FMV subtitle overlay). |
| `gfx/`, `tbl/` | Redrawn graphics manifest (`labels.tsv`), character encoding tables (`jp.tbl`, `en.tbl`), and VWF width table. |
| `glossary.md` | Binding names, terms and style rules. |
| `tools/` | Python build chain: unpack/repack, BPE/TAK codecs, extract, insert, graphics, FMV subtitles, lint, QA tour, release. |
| `tests/` | Unittest suite (identity, extract, engine, graphics, FMV, insert, debug). |
| `docs/re/` | Reverse-engineering notes (`discs-and-memory.md`, `compression.md`, `text-and-font.md`, `graphics.md`, `movies.md`). |
| `docs/decisions.md`, `docs/status.md`, `docs/status.json` | Rulings with their reasons; current progress and open bugs; each phase's check and whether it passed. |
| `docs/fonts.md` | Custom VWF fonts and their licences. |
| `AGENTS.md` | Instructions for coding agents (`CLAUDE.md` points to it). |

## Build your own patched discs

Needs Python 3.12+ and your own dump of the Japanese 3-disc game.

```sh
git clone https://github.com/mtlgames/harukaze-sentai-v-force-en
cd harukaze-sentai-v-force-en
# Copy your three discs (.bin + .cue) into rom/ matching rom.sha1, then:
python -X utf8 build.py                                # -> build/vforce_en_disc{1,2,3}.bin + .cue
python -X utf8 tools/check.py                          # unit tests + script lint
python -X utf8 tools/release.py --version 1.0          # full QA gates + verified xdelta3 patches & zip
```

## Support

If you enjoy this translation, you can support my work on Ko-fi:

[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/minhnhattonthat)

## Credits & Licence

- **Original game:** Harukaze Sentai V-Force is (c) Ving (1996). This is an unofficial fan translation and is not
  affiliated with Ving. Do not share pre-patched ROMs or disc images.
- **Translation & tools:** MIT licence (`LICENSE`). Custom 12px/8px VWF bitmap fonts are MIT-licensed (`docs/fonts.md`).
  The original Japanese text in `script/` is Ving's and is included only so the translation can be checked against it.
- **AI disclosure:** This translation, reverse engineering, and engineering pipeline were built with extensive AI
  assistance (Claude by Anthropic and Gemini by Google). Corrections and native-speaker feedback are very welcome.
