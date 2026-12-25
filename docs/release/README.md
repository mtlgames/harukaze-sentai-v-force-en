# Harukaze Sentai V-Force — English Fan Translation v{VERSION}

Unofficial English fan translation of **Harukaze Sentai V-Force** (はるかぜ戦隊Vフォース; PlayStation, Ving, 1996,
SLPS-00578 / SLPS-00579 / SLPS-00580).

No copyrighted game data or pre-patched disc images are included. You must supply your own clean dump of the 3 Japanese
discs.

## How to patch

This archive contains three xdelta3 patches — one per disc:

- `Harukaze_Sentai_V-Force_EN_v{VERSION}_Disc1.xdelta`
- `Harukaze_Sentai_V-Force_EN_v{VERSION}_Disc2.xdelta`
- `Harukaze_Sentai_V-Force_EN_v{VERSION}_Disc3.xdelta`

Apply each patch to its matching clean Japanese `.bin` file using **Delta Patcher**, **xdelta UI**, **RomPatcher.js**,
or the `xdelta3` CLI (with `-B` set to at least the disc size, e.g. `-B 720000000`):

```sh
xdelta3 -d -B 720000000 -s "Harukaze Sentai V-Force (Japan) (Disc 1).bin" Harukaze_Sentai_V-Force_EN_v{VERSION}_Disc1.xdelta vforce_en_disc1.bin
xdelta3 -d -B 720000000 -s "Harukaze Sentai V-Force (Japan) (Disc 2).bin" Harukaze_Sentai_V-Force_EN_v{VERSION}_Disc2.xdelta vforce_en_disc2.bin
xdelta3 -d -B 720000000 -s "Harukaze Sentai V-Force (Japan) (Disc 3).bin" Harukaze_Sentai_V-Force_EN_v{VERSION}_Disc3.xdelta vforce_en_disc3.bin
```

Create a matching `.cue` sheet beside each patched `.bin` (or copy and rename your original `.cue` so its `FILE` line
points to the patched `.bin`):

```text
FILE "vforce_en_disc1.bin" BINARY
  TRACK 01 MODE2/2352
    INDEX 01 00:00:00
```

## Base disc hashes (required)

{BASE}

MD5 hashes:
- Disc 1 (`SLPS-00578`): `944cefc703d8fc16462b61f5b9f44350`
- Disc 2 (`SLPS-00579`): `cf5257e98c68f5516077c4ec74831b3c`
- Disc 3 (`SLPS-00580`): `bc65c5a1c1cd70841ea5e12e654d4bdb`

## Patched disc hashes (v{VERSION})

{PATCHED}

## Translation status

| Part | Status |
|---|---|
| Dialogue, briefings, character bios, glossary (all 15 stages) | Translated (1,715 in-game strings; 100% runtime text coverage) |
| Menus, units, pilots, weapons, options, system messages | Translated (custom 12px/8px proportional VWF fonts, widened menus) |
| Title logo, VING splash, HUD labels, all 6 status screen backgrounds | Translated (all 29 bitmap/tile graphics G01–G29 redrawn in English) |
| Name entry | Not applicable (game has no player name entry) |
| Voiced anime FMVs (57 movies), opening/ending songs, credits roll | Subtitled in English via runtime MDEC overlay (Japanese audio and `.STR` video files untouched; burned-in Japanese video text remains behind the overlay) |
| PS1 BIOS Memory Card icon title | Kept in Shift-JIS (required by PlayStation BIOS Memory Card Manager) |

## Emulator & cold-boot notes

- **Tested in:** PCSX-Redux (QA fork `qa-2`, Japanese SCPH-5500 BIOS) across all 3 discs, all 15 chapters, Options
  submenus, animated battles, stress saves, FMV subtitles, and ending credits.
- **Cold-boot required:** Always start from a cold boot or a standard PlayStation `.mcd` Memory Card save. Do not load
  savestates made on the unpatched Japanese game or an older patch version, as savestates carry old executable code and
  VRAM.
- **Controls:** Circle confirms menus, advances text, and skips movies; Cross cancels / opens the Map System Menu; Start
  opens the Title Menu; L1/R1 or Left/Right cycle pages.

## Known issues

- None blocking. The original game shares one header string (`Data Save / Memory Card 1`) on both the Load Game and Data
  Save screens.
- The "Ving Best" re-release (`SLPS-02340..02342`) and Sega Saturn port are not supported.
- Bug reports and corrections are welcome at `https://github.com/mtlgames/harukaze-sentai-v-force-en/issues`.

## Credits & Licence

- Unofficial fan translation; not affiliated with Ving. Do not distribute pre-patched ROMs or disc images.
- Harukaze Sentai V-Force is (c) Ving (1996).
- Translation, assembly hooks, custom VWF fonts, and tools are MIT-licensed.
- Built with extensive AI assistance (Claude by Anthropic and Gemini by Google).
