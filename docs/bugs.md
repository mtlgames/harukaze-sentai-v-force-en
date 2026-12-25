# Playtest Bugs & Rulings

Tracked from release-candidate turn-by-turn playtesting (`tools/run_skill.py play.py`, PCSX-Redux with `scph5500.bin`)
across all 15 stages (Discs 1–3), menus, Options submenus, tactical combat, save/load, FMV subtitles, and ending credits.

- Open issues use `- [ ]` (blocks `tools/release.py`).
- Fixed or ruled issues use `- [x]` with build/commit or ruling note.

## Release Candidate Playtest Summary (v1.0 — 2026-12-25)

All 15 chapters and core gameplay/menu flows played turn-by-turn on the built 3-disc release candidate
(`build/vforce_en_disc{1,2,3}.cue`, verified against `work/saves/pt_d{1,2,3}.mcd` and fresh build states):

- **Disc 1 (`vforce_en_disc1.cue`):**
  - Cold boot -> Title (`HARUKAZE SENTAI V-FORCE`, `New Game` / `Prologue 1` / `Load Game` / `Resume Game` / `Options`).
  - Options -> `Movie Theater` (played Opening Theme `"Wind"` `VF070` with live top credits + bottom lyrics), `Music`, `Characters` (opened `Kagetsu Aoi` bio), `Glossary` (opened `Aoi Conglomerate`).
  - **Stage 1** (`pt_s01`, `d1_menu`): opening FMV `VF001` subtitles, pre-stage prompt, dialogue, stage banner, tactical map, Status screens (`Overall` / `Pilot Abilities`), live Combat Preview (`Hit Rate 100%`), animated battle (`Federation ATK` vs `Bask Army DEF`), `EXP+10` popup, Stage Clear save prompt, Game Over retry prompt.
  - **Stage 2** (`pt_s02`): pre-stage dialogue + launch FMV `VF007` runtime subtitle (`"Wow! Wow! The power's on a whole other level!"`).
  - **Stage 3** (`pt_s03`): pre-stage dialogue, `STAGE 3 / Clash at Sea` banner, tactical map (`Regulus / Mizuki Aoi`).
  - **Stage 4** (`pt_s04`): `Transform! Delta Liber` banner, tactical map, live unit movement & disabled `Move` label.
  - **Stage 5** (`pt_s05`): `Zero-Gravity Battle` banner, tactical map, live unit movement.
- **Disc 2 (`vforce_en_disc2.cue`):**
  - Cold boot Prologue 2 FMV runtime subtitles (`"40,000 light-years from Earth..."`), Title (`Prologue 2`), Memory Card Load & in-game Save (`"Checking the Memory Card..."` -> `"Saving..."` -> `"Game saved."`).
  - **Stage 6** (`pt_s06`, `d2_s06`): opening FMV `VF015` subtitles, pre-stage Prep Menu, `"Change unit loadouts"` (`Natsuki Regulus / Mizuki Regulus / Kagetsu Regulus`), pre-stage dialogue, `STAGE 6 / Gimos the Warrior`.
  - **Stage 7** (`pt_s07`): pre-stage dialogue (Tsurugi), `STAGE 7 / To Venus`, tactical map.
  - **Stage 8** (`pt_s08`): pre-stage dialogue (Dain), `STAGE 8 / Dain's Domain`, tactical map.
  - **Stage 9** (`pt_s09`): `Regulus Destroyed` banner and Venus map opening.
  - **Stage 10** (`pt_s10`): `Altamira, Launch!` banner, VRS pilot dialogue (`"VRS Avail Kai, launching!"`), tactical map & live movement.
- **Disc 3 (`vforce_en_disc3.cue`):**
  - Cold boot Prologue 3 FMV runtime subtitles (`"Venus, in our solar system..."`), Title (`Prologue 3`), Memory Card Load & in-game Save.
  - **Stage 11** (`pt_s11`, `d3_s11`): opening FMV `VF029` subtitles (Gimos & Gaichi), pre-stage Prep Menu, pre-stage dialogue, `STAGE 11 / Gimos Returns`.
  - **Stage 12** (`pt_s12`): `The Siazo Menace` banner, tactical map (`Reliable View / Attack×2`), live movement.
  - **Stage 13** (`pt_s13`): Fortress Gask tactical map + live animated battle (`Federation ATK` vs `Bask Army DEF`, `NO PILOT`, `Albertus` vs `Ephis Luca`).
  - **Stage 14** (`pt_s14`): `Emperor Moralei Oyster` banner, tactical map (`Reliable View / Attack×2`), live movement.
  - **Stage 15** (`pt_s15`, `pt_ending`): pre-stage dialogue (`"So these are... / the bioweapons..."`), `STAGE 15 / The Final Battle`, and Disc 3 Movie Theater Ending Credits `VF052` (simultaneous top English staff credits over dark translucent strip + bottom song lyrics).

### Findings & Rulings

- [x] step 0002 (d1_menu / d2_s06 / d3_s11) - wording - Load Game screen - top-left header reads `"Data Save / Memory Card 1"` after picking `"Load Game"` from the Title Menu - **Ruled non-bug (original game behaviour):** verified against `work/qa/tour_jp/menus_title/sheet_02.png` and `script/exe.json`; the original Japanese executable shares a single header string (`exe_80011AEC`, `"データセーブ\nメモリーカード１"`) for both Save and Load screens.
