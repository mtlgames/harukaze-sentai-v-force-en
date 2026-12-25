# Graphics Text Survey

Every image/tile asset across all three discs was unpacked, rendered, inspected on contact sheets, and checked with `ocr_jp.py` (200 rendered images) plus EXE disassembly for raw tile files (`ETC/PARTS.DAT`, `MAP/MAP_ETC.CIP`).

## 1. Asset Container Summary (verified)

| Container | Format | Count | Contains Japanese Text? |
|---|---|---:|---|
| `WALL/WALL.BPE` | BPE -> 8bpp PS1 TIM | 7 | **Yes (2):** `[001]` title logo, `[006]` tiled wallpaper |
| `WALL/WALL2.BPE` | BPE (sector-aligned) -> 8bpp PS1 TIM | 30 | **Yes (1):** `[001]` VING publisher splash |
| `ETC/STS_BG.BPE` | BPE -> `"BG0\0"` 40×30 4bpp tilemap | 6 | **Yes (all 6):** Status, unit specs, pilot, weapon, option, unit list screens |
| `ETC/PARTS.DAT` | Raw linear 4bpp sprites at fixed offsets | 21 chunks | **Yes (18 chunks):** Battle/map HUD & window labels |
| `ETC/EFFECT.PAC` | Uncompressed `"SPR\0"` 4bpp sprites | 16 | **Yes (2):** `[14]` ダメージ, `[15]` クリティカル (`[07]` MISS!, `[12]` GAME OVER, `[13]` STAGE CLEAR are already English) |
| `ETC/FACE.BPE` | BPE -> 80×80 8bpp PS1 TIM | 52 | No (pilot portraits only) |
| `ETC/UNIT.BPE` | BPE -> `"SPR\0"` 80×52 4bpp | 55 | No (mech/ship sprites only) |
| `ETC/WEAPON.BPE` | BPE -> 32B CLUT + 64×40 4bpp | 32 | No (weapon icons only) |
| `MAP/MAP_ETC.CIP` | 2240B table + 24× (40×20 4bpp) | 24 | No (isometric diamond range/cursor overlays) |
| `MAP/VF_ST*.QMP` | `"QMP\0"` isometric stage maps | 14 | No (terrain tiles + map grids) |
| `ZMOV/VF070.STR`, `VF052.STR` | MDEC FMV video frames | 2 | Burned-in OP/ED credits & title card (handled via runtime subtitle overlay; see [movies.md](movies.md)) |

## 2. File Formats (verified: disassembly + full render)

### `"BG0\0"` (`ETC/STS_BG.BPE`)
```
0x00..0x03  "BG0\0"
0x04..0x05  u8 tile_w (8), u8 tile_h (8)
0x06..0x07  u16 num_tiles  (max 256; tilemap is u8!)
0x08..0x09  u16 map_w (40 = 320px), u16 map_h (30 = 240px)
0x0C..0x0D  u16 total_size
0x0E..0x0F  u16 flags (1)
0x10..0x2F  u16[16] PS1 RGB555 palette
0x30..0x4DF u8[40*30] tilemap (1,200 bytes)
0x4E0..     u8[num_tiles * 32] 8×8 4bpp tiles (linear rows, low nibble = left pixel)
```
**Constraint:** Tilemap indices are 1 byte (`u8`), so each `STS_BG` screen MUST stay at `<= 256` unique 8×8 tiles after redrawing (`000` is currently 209 tiles — plenty of headroom if deduplicated cleanly).

### `"SPR\0"` (`ETC/EFFECT.PAC`, `ETC/UNIT.BPE`)
```
0x00..0x03  "SPR\0"
0x04..0x07  u32 total_size
0x08..0x0B  u16 width, u16 height
0x0C        u8 unk, 0x0D u8 num_frames, 0x0E..0x0F u16 flags (bit 0 = has 32B CLUT)
0x10..0x2F  u16[16] PS1 RGB555 palette (if flags & 1)
0x30..      linear 4bpp pixels (width * height / 2 * num_frames)
```

### `ETC/PARTS.DAT` (5,312 B = `0x14C0`, verified from all 28 xrefs to `0x80068080`)
Raw linear 4bpp chunks blitted via `0x8001B8F4(win, x, y, w, h, parts_ptr + off)`. Every byte `0x0000..0x14BF` is mapped below.

## 3. Complete Graphics-Text Inventory (In Scope per Decision D5)

All 29 rows are redrawn by `tools/gfx.py` (wording and places in `gfx/labels.tsv`, which wins over "Proposed English");
none is kept Japanese. `tests/test_gfx.py` fails if a row still holds the original pixels. Burned-in movie text (title card,
credits) stays in the picture, with English over it from `script/fmv/` (`fmv_credit`).

| ID | File & Entry / Offset | Size | Original Japanese | Proposed English | Notes |
|---|---|---|---|---|---|
| G01 | `WALL/WALL.BPE[001]` | 320×240 TIM | はるかぜ戦隊 Vフォース | Harukaze Sentai / V-FORCE | Title logo; official `V FORCE` emblem appears in `WALL.BPE[002]` |
| G02 | `WALL/WALL.BPE[006]` | 320×240 TIM | Vフォース (tiled watermark) | V-FORCE (tiled watermark) | Silver embossed background wallpaper |
| G03 | `WALL/WALL2.BPE[001]` | 320×240 TIM | VING / ビング株式会社 | VING / VING CO., LTD. | Boot splash screen |
| G04 | `ETC/STS_BG.BPE[000]` | 320×240 BG0 | 搭乗, 武器, 機体, オプション, 総合性能, 耐久, 装甲, 回避, 対バルカン, 対ミサイル, 対ビーム, 移動力, 攻撃回数 | Pilot, Weapon, Unit, Option, Overall Specs, HP, Armor, Evade, vs Vulcan, vs Missile, vs Beam, Move, Attacks | Unit status overview (`LV`/`EXP` already EN) |
| G05 | `ETC/STS_BG.BPE[001]` | 320×240 BG0 | 基本機体性能, 機体, 耐久, 装甲, 回避, 対バルカン, 対ミサイル, 対ビーム, 移動力, 攻撃回数, 武器, 弾数 | Base Unit Specs, Unit, HP, Armor, Evade, vs Vulcan, vs Missile, vs Beam, Move, Attacks, Weapon, Ammo | Base mech specs screen |
| G06 | `ETC/STS_BG.BPE[002]` | 320×240 BG0 | 搭乗, 搭乗者 能力, 操縦技術, 予知, 反応速度, 集中力, 運, 能力による追加修正, 回避, 攻撃, 命中, 対地, 対空, 対艦 | Pilot, Pilot Abilities, Piloting, Foresight, Reflex, Focus, Luck, Ability Modifiers, Evade, Atk, Hit, Ground, Air, Ship | Pilot status screen |
| G07 | `ETC/STS_BG.BPE[003]` | 320×240 BG0 | 武器 性能, 対地, 対空, 対艦, 攻撃, 命中, 射程, 弾数 (×4) | Weapon Specs, Ground, Air, Ship, Atk, Hit, Range, Ammo | Weapon status screen |
| G08 | `ETC/STS_BG.BPE[004]` | 320×240 BG0 | オプション効果説明 | Option Effects | Option description window |
| G09 | `ETC/STS_BG.BPE[005]` | 320×240 BG0 | 部隊リスト, ページ, 搭乗 | Force List, Page, Pilot | Unit list screen |
| G10 | `ETC/EFFECT.PAC[14]` | 64×16 SPR | ダメージ | DAMAGE | Battle damage banner (match style of `[07]` MISS!) |
| G11 | `ETC/EFFECT.PAC[15]` | 96×16 SPR | クリティカル | CRITICAL | Battle critical banner |
| G12 | `ETC/PARTS.DAT` `0x0120` | 32×48 4bpp | 搭乗 / 機体 / 耐久 | Pilot / Unit / HP | Stacked 3-row label (`0x8002ADE4`, `0x80037010`) |
| G13 | `ETC/PARTS.DAT` `0x0420` | 32×24 4bpp | 攻撃 / 命中 | Atk / Hit | Stacked 2-row label (`0x80028F3C`, `0x8002AFB4`) |
| G14 | `ETC/PARTS.DAT` `0x05A0` | 32×24 4bpp | 装甲 / 回避 | Arm / Evd | Stacked 2-row label (`0x8002AE9C`) |
| G15 | `ETC/PARTS.DAT` `0x0720` | 32×16 4bpp | 攻撃 (boxed) | ATK (boxed) | Combat attacker header (`0x8002AF50`, `0x80037228`) |
| G16 | `ETC/PARTS.DAT` `0x0820` | 32×16 4bpp | 防御 (boxed) | DEF (boxed) | Combat defender header (`0x8002AE10`, `0x8003727C`) |
| G17 | `ETC/PARTS.DAT` `0x0920` | 32×16 4bpp | 耐久▶ | HP▶ | Status/equip label (`0x80026988`) |
| G18 | `ETC/PARTS.DAT` `0x0A20` | 32×16 4bpp | 射程 | RNG | Weapon equip label (`0x80028DF0`) |
| G19 | `ETC/PARTS.DAT` `0x0B20` | 32×16 4bpp | 弾数 | AMO | Weapon equip label (`0x80028E64`) |
| G20 | `ETC/PARTS.DAT` `0x0C20` | 40×16 4bpp | ▼対地 | ▼GND | Target-type badge (`0x80028FB0`, `0x8002AF7C`) |
| G21 | `ETC/PARTS.DAT` `0x0D60` | 40×16 4bpp | ▼対空 | ▼AIR | Target-type badge (`0xC20 + 1*0x140`) |
| G22 | `ETC/PARTS.DAT` `0x0EA0` | 40×16 4bpp | ▼対艦 | ▼SHP | Target-type badge (`0xC20 + 2*0x140`) |
| G23 | `ETC/PARTS.DAT` `0x0FE0` | 44×16 4bpp | 移動力▶ | MOVE▶ | Move stat label (352 B at `0x0FE0..0x113F`) |
| G24 | `ETC/PARTS.DAT` `0x1180` | 16×8 4bpp | ▼対 | ▼vs | Defense-type prefix (`0x8002AE3C`; `0x1140` `LV` already EN) |
| G25 | `ETC/PARTS.DAT` `0x11C0` | 32×8 4bpp | バルカン | VULCN | Defense-type label (`0x80026324`, `0x80028F04`, `0x8002AE74`) |
| G26 | `ETC/PARTS.DAT` `0x1240` | 32×8 4bpp | ミサイル | MISSL | Defense-type label (`0x11C0 + 1*0x80`) |
| G27 | `ETC/PARTS.DAT` `0x12C0` | 32×8 4bpp | ビーム | BEAM | Defense-type label (`0x11C0 + 2*0x80`) |
| G28 | `ETC/PARTS.DAT` `0x13C0` | 16×16 4bpp | デコイ (boxed) | DCY (boxed) | Active buff badge (`0x1340` `ECM` already EN) |
| G29 | `ETC/PARTS.DAT` `0x1440` | 16×16 4bpp | バリア (boxed) | BAR (boxed) | Active buff badge |

*(Note: `ETC/PARTS.DAT` `0x0000..0x011F` are 9 window-border 8×8 tiles; `0x1140` is `LV`; `0x1340` is `ECM`.)*
*(Note: Phase 5 marker tour and Phase 8 emulator QA will verify that no screen uses any unlisted tile-drawn Japanese.)*
