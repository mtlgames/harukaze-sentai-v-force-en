# Discs, Executable, and Memory Map

## 1. Three-Disc Layout (verified: `dumpsxiso` + SHA-1 comparison across all 3 discs)

All three discs (`SLPS-00578`, `SLPS-00579`, `SLPS-00580`) share the **exact same executable and non-FMV game data**:

- **Byte-identical across Disc 1, 2, 3:**
  - `SLPS_005.78` == `SLPS_005.79` == `SLPS_005.80` (362,496 bytes, 0 bytes diff)
  - `ETC/*`: `EFFECT.PAC`, `FACE.BPE`, `FONT12.DAT`, `FONT8.DAT`, `MACH.BIN`, `PARTS.DAT`, `PILOT.BIN`, `STS_BG.BPE`, `UNIT.BPE`, `WEAPON.BIN`, `WEAPON.BPE`
  - `MAP/*`: `MAP_ETC.CIP`, `VF_ST01.QMP`..`VF_ST09.QMP`, `VF_ST11.QMP`..`VF_ST15.QMP` (14 map files; no `VF_ST10.QMP`)
  - `TALK/TALK.BPE`
  - `WALL/WALL.BPE`, `WALL/WALL2.BPE`
  - `BGM/*`: 15 `BGM*.PAC`, `BGM020.VB`, `BGM020.VH`
  - `ZMOV/AMOV.BIN`, `ZMOV/CVOICE.XA`, `ZMOV/VF070.STR` (opening theme)
- **Differs per disc:**
  - `SYSTEM.CNF` (points `BOOT = cdrom:\SLPS_005.78;1` / `.79` / `.80`)
  - `DISK.ID` (29 bytes: `はるかぜ戦隊Ｖフォース CD 1\r\n`, `2`, `3`)
  - `ZMOV/BTL.BIN` & `ZMOV/BTL.STR` (Disc 1 == Disc 2: 221,409 KB; Disc 3 differs: 175,222 KB)
  - `ZMOV/VF*.STR` story movies (Disc 1: 17 movies, Disc 2: 17 movies, Disc 3: 26 movies; 58 unique total)

### Magic `DISK.ID` Check (verified: disassembly `0x8001955C..0x80019628`)
`0x8001955C` reads `DISK.ID`, places a NUL at offset 25 (`0xc9($sp)`), and compares bytes `0..24` via `strcmp` (`0x80052040`) against the EXE string at `0x800101CC` (`'はるかぜ戦隊Ｖフォース CD'`). It then reads `DISK.ID[26] - '0'` as the disc number (1..3).
**Ruling:** Do NOT translate `0x800101CC` or `DISK.ID` — both are magic signatures compared byte-for-byte.

## 2. PS-X EXE Header & Sections (verified: header + `0x80039C5C` startup disassembly)

- File size: `0x58800` (362,496 B): `0x800`-byte PS-X EXE header + `0x58000` body.
- Load address (`t_addr`): `0x80010000` (`t_size = 0x58000`, end = `0x80068000`).
- Entry point (`pc0`): `0x80039C5C`; stack (`s_addr`): `0x801FFFF0`.
- File-offset-to-RAM conversion: `ram_addr = file_offset - 0x800 + 0x80010000` (`armips .open FILE, 0x8000F800`).
- Global pointer (`$gp`): initialized at `0x80039CDC..0x80039CE0` to **`0x80067C84`**.
- BSS zero-fill at startup (`0x80039C5C..0x80039C78`): `0x80067F64..0x80082AC8`.
- Heap init (`0x80039CAC..0x80039CEC`): starts at `0x80082AC8` (passed to `InitHeap` / `0x80039d78`).
- No overlays exist: the entire game code lives in `SLPS_005.78` (`0x80012F40..0x80053620`).

### EXE Layout
- `0x80010000..0x80012F3F`: `.rdata` — filenames, game strings (`0x800101BC..0x80011F5F`), jump tables (`0x80010618`, `0x80010790`), Psy-Q SDK debug strings (`0x80011F60..0x80012F3F`)
- `0x80012F40..0x8005361F`: `.text` — game code + Psy-Q libraries
- `0x80053620..0x80067F63`: `.data` & `.sdata` — font lookup tables (`0x80053630`, `0x8005367C`), `TAK\0` opcode table (`0x80053B20`), short strings (`0x80067CC4..0x80067F62`)

## 3. Runtime RAM Regions & Fixed Load Buffers (verified: `0x80019A24` & `0x80013760..0x80013930`)

At startup, `0x80019A24` allocates the heap via `0x80051e1c` and carves 5 regions using the KB-size table at `0x80053624`:

| Region | Pointer global | Size | Contents / Fixed Load Buffers |
|---|---|---|---|
| 0 | `0x8006F550` | 264 KB (`0x42000`) | 2× `TAK\0` decomp slots (`0x4000` each @ `*(0x8006813C)`/`+4`), `PARTS.DAT` (`0x1800` @ `*(0x80068080)`), `FONT8.DAT` (`0x800` @ `*(0x80068130)`), `FONT12.DAT` (`0xF800` @ `*(0x8006814C)`), `STS_BG.BPE` (`0x4800` @ `*(0x800680A0)`), `MACH.BIN` ×2 (`0x1800` each @ `*(0x800680F8)`/`+4`), `PILOT.BIN` (`0x800` @ `*(0x80068158)`), `WEAPON.BIN` (`0x1000` @ `*(0x8006807C)`), plus working buffers |
| 1 | `0x8006F554` | 256 KB (`0x40000`) | `FACE.BPE` (`0x31000` @ `*(0x800680F4)`), `UNIT.BPE` (`0xF000` @ `*(0x80068120)`) |
| 2 | `0x8006F558` | 272 KB (`0x44000`) | `WALL.BPE` (`0x2A800` @ `*(0x8006810C)`), **`TALK.BPE` (`0x15800` @ `*(0x80068104)`)**, `WEAPON.BPE` (`0x4000` @ `*(0x80068078)`) |
| 3 | `0x8006F55C` | 256 KB (`0x40000`) | Scratch / streaming (`WALL2.BPE` entry loads, MDEC ring/slice buffers via `*(0x8006F55C)`) |
| 4 | `0x8006F560` | 256 KB (`0x40000`) | Ring/bump pools: `0x8007F750` (192 KB = `0x30000`), `0x8007F760` (64 KB = `0x10000`) |

**Total allocated by `0x80019A24`:** 1,304 KB (`0x146000`), ending around `~0x801C9000`.

### Critical Fixed Load Limits (verified at `0x80013760..0x80013930` & `0x80019A94..0x80019BC8`)
- `TALK.BPE` compressed size cap: **`0x15800` (88,064 B)** (original is 86,500 B — only 1,564 B headroom unless we expand Region 2!).
- Each decompressed `TAK\0` script cap: **`0x4000` (16,384 B)** (original max is 10,584 B in `010.bin` — 5,800 B headroom).
- `WALL.BPE` compressed size cap: **`0x2A800` (174,080 B)** (original is 173,624 B — only 456 B headroom; expand Region 2 if redrawn title logo / wallpaper grows!).
- `STS_BG.BPE` compressed size cap: **`0x4800` (18,432 B)** (original is 16,564 B — 1,868 B headroom).
- `PARTS.DAT` load size: `0x1800` (6,144 B; original is 5,312 B, fixed offsets inside file).
- `FONT12.DAT` load size: `0xF552` (buffer `0xF800`).

## 4. Free Space Candidates (verified: binary scan + memory map)

1. **PS1 RAM above heap (`0x801C9000..0x801FC000`, ~204 KB):** Completely unused between the end of Region 4 and the stack top (`0x801FFFF0`). Region 2 (`WALL.BPE`/`TALK.BPE`) can easily be expanded by updating `0x80053624[2]`, `0x80019BB4`/`0x80019BC4`, and the CD load sizes at `0x800138E8..0x80013914`. (Verify no heap/stack collision with a write watch during Phase 5.)
2. **PS-X EXE expansion:** Because `t_size` (`0x58000`) ends right at `0x80068000` and BSS starts at `0x80067F64`, appending code/strings past `0x80068000` would overlap BSS. Instead, hook payloads/new strings can either:
   - Live in dedicated RAM loaded at boot from a new or appended file (cleanest, zero BSS shift, ~200 KB available at `0x801C9000`), OR
   - Reuse zero-filled candidates inside the EXE **only after proving them unused**:
     - `0x80066148..0x800671B0` (`0x1068` = 4,200 B, **guess** — verify no pointer/write hits before use)
     - `0x800674F0..0x80067908` (`0x418` = 1,048 B, **guess**)
     - `0x80067F62..0x80068000` (`0x9E` = 158 B, **guess** — overlaps BSS start at `0x80067F64`!)
3. **Disc space:** Discs 1–3 are 600–690 MB each, well under the 74-minute CD limit; `mkpsxiso` cleanly repacks any grown files.

## 5. Key Gameplay State Globals (for Phase 2 Debug Tool, verified: disassembly)

- `0x8007F8E6` (u8, `-0x71a(0x8008)`): Current stage number (`1..15`; `< 16` loops in `0x800139CC..0x80013A0C` calling `0x8002E8E4`).
- `0x80067E6E` (u8): Return-to-title flag.
- `0x8007F722` (u8, `-0x8de(0x8008)`): Dev flag — if non-zero, loads raw `TALK\TALK%3.3d.TP` instead of `TALK.BPE`.
- `0x800139C4`: Calls `0x80027FDC` (title/menu controller), then enters stage loop `0x8002E8E4`.
- Leftover developer debug menus exist intact inside `TALK.BPE` entries **28** (`デバッグモード`: Map 1–15 warp, Movie player all 58 movies, Battle anim, BGM, SFX, Face, Equip test, BG viewer, Debug Mode 2) and **18** (`デバッグモード２`: Event check, Power-up / SAIKYO, Turn counter, Unit/Stage reset).
