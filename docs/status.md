# Status

Updated at the end of every session. Keep it to what the next session needs; history is in git.

- **Phase:** 2. Debug tool, not started. Last build: unmodified copies of the discs (2026-12-25).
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
- **Next:** Phase 2, debug tool. Build `tools/debug/` warp (`scenes.tsv` + Lua hook) to reach every stage/menu/screen/movie from cold boot (use stage var `0x8007F8E6`, main loop `0x800139C4`, and the intact leftover debug menus in `TALK.BPE[28]` and `[18]`), plus save-file testing and an in-game string viewer.
- **Not checked:** dump hashes against Redump (no entry found); "Ving Best" re-release (SLPS-02340..02342) and Saturn version are out of scope.
- **Open bugs:** none.
- **Waiting on the user:** nothing.
