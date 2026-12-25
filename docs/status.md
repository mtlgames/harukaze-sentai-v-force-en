# Status

Updated at the end of every session. Keep it to what the next session needs; history is in git.

- **Phase:** 3. Identity build, not started. Last build: unmodified copies of the discs (2026-12-25).
- **Done:**
  - Phase 0, setup: emulator, BIOS, disc tools fetched; self-check and smoke pass; guard and pre-commit hooks work.
  - Phase 1, research and recon: full RE documented in [docs/re/README.md](re/README.md) (`discs-and-memory.md`,
    `compression.md`, `text-and-font.md`, `graphics.md`, `movies.md`). Key findings:
    - All 3 discs share byte-identical `SLPS_005.78`/`.79`/`.80` and all non-FMV data (`ETC/`, `MAP/`, `TALK/`, `WALL/`, `BGM/`, `CVOICE.XA`). Only `SYSTEM.CNF`, `DISK.ID` (magic-checked against `0x800101CC`), `BTL.BIN`/`BTL.STR` (D3), and the 58 `VF*.STR` anime movies differ.
    - All 7 `.BPE` archives use Philip Gage BPE (`"BPEver@\0"` + checksum; 207/207 entries decompressed, 4/4 compressor roundtrips verified). `WALL2.BPE` is `0x800`-sector aligned for streamed loads.
    - Text lives in `SLPS_005.78` (`0x800101BC..0x80011F5F` and `0x80067CC4..0x80067F62`), `TALK/TALK.BPE` (25 `"TAK\0"` scripts, 1,198 string instructions cleanly walked, opcodes `0x1C`/`0x1F`/`0x4B`), and `ETC/MACH.BIN` (92 SJIS), `ETC/PILOT.BIN` (46 SJIS), `ETC/WEAPON.BIN` (93 HWK/ASCII + 2 SJIS).
    - Fonts: `FONT8.DAT` (8×8, built-in single-byte ASCII/HWK) and `FONT12.DAT` (12×12, 3,489 JIS glyphs). Control-code gotcha: `,` (`0x2C`) pauses 30 frames (`&` escapes literals); `@` = newline; `$C` = clear; `#X` = fg color; `_` = button wait.
    - Graphics-text survey: 29 items (G01–G29) across `WALL.BPE` (`[001]` logo, `[006]` wallpaper), `WALL2.BPE` (`[001]` VING splash), `STS_BG.BPE` (all 6 `"BG0\0"` status screens), `EFFECT.PAC` (`[14]` ダメージ, `[15]` クリティカル), and `ETC/PARTS.DAT` (18 raw linear 4bpp HUD labels).
    - 58 voiced anime FMVs (`VF*.STR`, 1,248 MB, ~66 min) incl. burned-in OP/ED credits in `VF070`/`VF052`; plan runtime MDEC subtitle overlay hook (`0x80022BDC`/`0x800232D4`) so `.STR` files stay untouched.
    - RAM map: 5 regions = 1,304 KB (`0x80082AC8..~0x801C9000`), leaving ~204 KB free RAM below stack (`0x801FFFF0`). Fixed load caps: `TALK.BPE` `0x15800` (1.5 KB spare), `WALL.BPE` `0x2A800` (456 B spare), `TAK` decomp slot `0x4000`.
  - Phase 2, debug tool: complete cold-boot warp, save editor, and in-game string viewer (`56/56` scenes+saves + `5/5` string viewer verified, exit 0 in 57 s):
    - `tools/debug/warp.lua` + `tools/debug/scenes.tsv`: 53 cold-boot scenes with real game RAM proof flags covering VING splash, title, title menus, Options + all 4 unlocked submenus (incl. opened Character Bio & Glossary entries), pre-stage opening/dialogue/prep/equip/weapon-equip, all 15 stages (`stage01_map`..`stage15_map`), Move, Attack weapon select, Combat preview & battle, Option menu, all 6 `STS_BG` status screens (`status_overview`, `status_unit`, `status_pilot`, `status_weapon`, `status_option`, `map_forcelist`), Map System Menu, Objective, Suspend, Config, retail secret cheat (`018.bin` ev 100 via `0x8007F721 |= 0x10` + Select+L2), Stage Clear banner & save intermission, Data Save, Game Over, and Stage 15 Ending. Supports opt-in `GOD`, `FAST`, `NOENC`.
    - `tools/debug/save.py` + `tools/debug/save_layout.md` + `tools/debug/make_base_save.lua`: full PS1 `.mcd` (`BISLPS-00578V-FORCE`) save editor with verified `sum16` checksums (`0x8002CB30`/`0x8002CF60`) and PS1 directory frame XORs; auto-captures game-written `work/saves/base.mcd` if absent; 3 edited cases (`case_stage01`, `case_stage04_max`, `case_all9slots`) pass `scene_states.py regen --sav-cases`.
    - `tools/debug/viewer.py` + `tools/debug/string_viewer.lua`: injects any `TALK.BPE` string ID (read directly from the `.cue`/`.bin` ISO9660) into offset `0x3000` of the live `0x4000`-byte TAK buffer in RAM, renders through `0x8001C23C` in either the portrait dialogue box or wide glossary box at full unthrottled speed (no `--debugger`), logs `TEXT <hex_id>` for `textcover.py`, and generates contact sheets.
    - Unit tests in `tests/test_debug.py` (7/7 tests pass in `tools/check.py`).
- **Next:** Phase 3, identity build. Implement `dumpsxiso` unpack + `mkpsxiso` repack (plus `.BPE` unpack/repack) with no edits and verify byte-identical disc images against all 3 original discs as a test in `tests/`.
- **Not checked:** dump hashes against Redump (no entry found); "Ving Best" re-release (SLPS-02340..02342) and Saturn version are out of scope.
- **Open bugs:** none.
- **Waiting on the user:** nothing.
