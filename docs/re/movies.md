# FMVs, Audio, and Subtitle Architecture

## 1. Movie & Voice Assets (verified: full filesystem scan + `AMOV.BIN` + `ffmpeg` sample)

- **`ZMOV/VF*.STR`:** **58 unique full-screen 320×240 anime cutscenes** totaling **1,247.7 MB** (~59,567 frames across 3 discs, ~66 minutes at 15 fps):
  - Disc 1 (17 files, 425.8 MB): `VF001`–`VF014`, `VF064`–`VF065` (Prologue 1), `VF070` (Opening Theme "Wind")
  - Disc 2 (17 files, 412.9 MB): `VF015`–`VF028`, `VF062`–`VF063` (Prologue 2), `VF070`
  - Disc 3 (26 files, 491.6 MB): `VF029`–`VF035`, `VF037`–`VF052` (`VF052` = Epilogue + Ending Credits), `VF061` (Prologue 3), `VF066`, `VF070`
  - All 58 files are 2336-byte Mode 2 XA sectors (`dumpsxiso` XA extraction) and **all 58 contain interleaved XA audio** (voiced Japanese anime dialogue / theme songs).
- **`ZMOV/AMOV.BIN`** (140 B = 70 × `u16`): Frame count for each `VF001`–`VF070` movie (`0` for unused IDs like 36, 53–60, 67–69).
- **`ZMOV/BTL.STR` & `ZMOV/BTL.BIN`:** Battle animation FMV clips (Disc 1 & 2 identical: 221 MB; Disc 3: 175 MB). `BTL.BIN` (4,608 B) holds sector offsets/lengths.
- **`ZMOV/CVOICE.XA`** (3,942 KB, identical across all 3 discs): Short battle voice clips (`\ZMOV\CVOICE.XA;1`).

TAK opcode `0x2B` plays a movie; its first argument is the number (verified: 170 uses in `TALK.BPE`, 58 distinct values, all of them
existing `VF` files). Play order per stage: `scripts:` lines in `docs/synopsis.md`.

## 2. Credits & Burned-In Video Text (verified: `ffmpeg` frame inspection)

- **`VF070.STR` (Opening Theme "Wind"):** Contains burned-in Japanese staff credits and title card over anime footage + `製作 VING ビング株式会社` end card.
- **`VF052.STR` (Epilogue "Harukaze Sentai"):** Contains the full scrolling Japanese ending staff credits over anime stills, followed by the final epilogue scene (note: the casket reads `GRASTARS`, giving an official English spelling).

## 3. MDEC Player & Runtime Subtitle Strategy (verified: `0x8002288C`, `0x80022F80`, `0x80023890` disassembly)

- `0x80023890` formats `ZMOV\VF%3.3d.STR`, passes `is24bit` (`0x48($s0)`) and frame count (`0x40($s0)`) to the Psy-Q MDEC player `0x80022F80`.
- `0x8002288C` sets up double-buffered display environments (`(0, 0)` and `(0, 240)`) and slice buffers (`*(0x800787C0)` / `*(0x800787C4)`), with slice width `0x18` halfwords (24-bit mode) or `0x10` halfwords (16-bit mode).
- The DMA callback `0x80022BDC` uploads each decoded 16×240 column slice to VRAM via `LoadImage`, and `0x800232C0..0x80023304` swaps the finished frame via `PutDispEnv` (`0x8003B4CC`).

### Runtime Subtitle Overlay Implementation (verified: `VF064` + `VF070` cold boot in JIT & `--debugger` R3000 interpreter)
Re-encoding 58 `.STR` files (1,248 MB) would embed hundreds of megabytes of original game footage in the xdelta patches (violating `patchaudit.py`'s 16 MB limit) and degrade MDEC video quality.
Instead, `tools/fmv_subs.py` compiles all 57 voiced/credited movies (`script/fmv/VF*.json`, 761 entries -> 873 timed cards -> 1,146 lines, 52,523 B) into a resident `"SUBS"` binary table appended to extended `ETC/FONT8.DAT` (loaded once at boot to `0x801E0000`, RAM pointer stored at `0x801E2FFC`, staying resident across disc swaps with ~28 KB headroom below `0x801F8000`). Two 4-byte MIPS hooks in `asm/vforce_en.asm` drive it:
- **`0x80022FD0` (`jal fmv_sub_init_hook` -> `0x8002288C`):** Parses `movie_id` (`1..70`) from `\ZMOV\VFnnn.STR;1` in `0x00($a0)` and stores it at `0x801E2FE0` (`0` for `BTL.STR` battle clips).
- **`0x800232D4` (`jal fmv_sub_frame_hook` -> `0x800212B0`):** Runs in main-thread context once all MDEC slices finish uploading to the offscreen 24-bit VRAM backbuffer (`MDEC_RECT[rectid ^ 1]`) and before `VSync(4)` + `PutDispEnv`. Computes the 1-based STR frame number from `0x344($gp)` / `0x340($gp)`, walks active cards (supporting simultaneous `fmv_sub` bottom 2-line dialogue and `fmv_credit` top 1–5-line credits), and composites each even-aligned 14-row 24-bit RGB888 strip via `StoreImage` -> `DrawSync(0)` -> 2-pass `VWF12` blitter (rounded 2px dark outline + `(+2,+2)` drop shadow, then crisp white foreground) -> `LoadImage` -> `DrawSync(0)` using the idle 64 KB `GPU_RING` (`0x8007F760`). Zero `.STR` bytes are modified.
