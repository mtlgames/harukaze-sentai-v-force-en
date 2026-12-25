# Text Encoding, Font Engine, and Script Formats

## 1. Fonts & Glyph Renderer (verified: `0x8001AB20`, `0x8001AC8C`, `0x8001B964`, `0x8001BDFC` disassembly)

The game ships two custom 1bpp bitmap fonts loaded into RAM at boot (`0x80013778..0x800137A4`), plus a BIOS 16×16 fallback:

| Font | File / Size | Format | Coverage |
|---|---|---|---|
| 8×8 (`size=8`) | `ETC/FONT8.DAT` (2,048 B) | 256 × 8 B (1bpp, MSB-first, 8×8) | Arrows `0x1C..0x1F`, ASCII `0x21..0x7E` (missing `"`, `'`, `?`, `@`, `` ` ``), half-width katakana `0xA1..0xDF`, misc symbols |
| 12×12 (`size=12`) | `ETC/FONT12.DAT` (62,802 B) | 3,489 × 18 B (1bpp packed 144 bits, MSB-first, 12×12) | Full JIS X 0208 Level 1 (`0x8140..0x84BE` via 19-entry range table at `0x80053630`; `0x889F..0x9872` via 32-entry row table at `0x8005367C`) |
| 4×4 (`size=4`) | Inline in EXE (`0x80067CBC`/`0x80067CBE`) | 4×4 dakuten (`0xDE`) / handakuten (`0xDF`) | Drawn at `(-4, -8)` above preceding 8px glyph (`0x8001BE44..0x8001BE74`) |
| 16×16 (`size=16`) | BIOS `Krom2RawAdd` (`B0:51` at `0x80039D18`) | PS1 BIOS kanji ROM | Fallback when `size` is not 4, 8, or 12 |

### How Glyphs Are Drawn (`0x8001B964` & `0x8001BDFC`)
- `0x8001AC8C` expands a 1bpp glyph into a 4bpp RAM buffer with foreground color (`win+0x10`), 1px drop-shadow color (`win+0x12`), and background fill (`win+0x14`).
- `0x8001B964` uploads that 4bpp bitmap directly into the window's VRAM strip via `LoadImage` (`0x8003AF44`) at `vram_x = win->vram_x + (x >> 2)`, `w_halfwords = size >> 2`.
- **Alignment implication for Phase 5:** `LoadImage` operates on 16-bit halfwords (4 pixels in 4bpp), so `0x8001B964` requires `x` to be a multiple of 4 pixels.
- **Built-in single-byte ASCII support:** In `0x8001BDFC`, any single-byte char (`< 0x100`, not `0xDE`/`0xDF`) is automatically drawn at **8×8** using `FONT8.DAT` (advancing `cursor_x` by 8px, clearing the top 4px when inside a 12px window). For crisp 12px-tall English (or proportional VWF), Phase 5 can either render 8×12 half-width ASCII into `FONT8.DAT` (requires updating the 8px glyph height to 12px) or hook `0x8001C23C` / `0x8001BDFC` with a 4bpp RAM line-buffer VWF uploaded via `LoadImage`.
- **Window struct (`$s0`/`$s1` in `0x8001BDFC`):** `+0x04/+0x06` = VRAM x/y offset, `+0x08/+0x0A` = width/height in px, `+0x0C/+0x0E` = cursor x/y, `+0x10/+0x12/+0x14` = fg/shadow/bg color indices (0..15), `+0x16` = font_size (8 or 12), `+0x17` = line_height, `+0x18` = baseline/bottom height, `+0x1C` = flags (`0x8000` `[` mode, `0x4000` `{` mode).
- **Auto-wrap:** When `cursor_x + char_width > win->width`, `0x8001BE78` wraps to `cursor_x = 0, cursor_y += line_height` with **no word logic** (character-level self-wrap!).

## 2. String Control Codes (verified: jump tables `0x80010618` and `0x80010790` in `0x8001C23C`)

| Sequence | Target | Effect |
|---|---|---|
| `0x20` `' '` | `0x8001C2D4` | Space: 8px if `[` active or `font_size==8`; `font_size` if `{` active; else in 12px mode `"  "` (two spaces) = 12px and `" "` (one space) = 6px |
| `#<hex>` | `0x8001C3E8` | Set foreground color index (`0`–`9`, `A`–`F`) |
| `$A` | `0x8001C4B0` | Carriage return (`cursor_x = 0`, keep `cursor_y`) |
| `$B<hex>` | `0x8001C5A0` | Set background color index |
| `$C` | `0x8001C478` | Clear entire window and reset cursor to `(0, 0)` |
| `$K` | `0x8001C500` | Clear from cursor to end of current line |
| `$L` | `0x8001C4C0` | Carriage return (`cursor_x = 0`) and clear current line |
| `$R` | `0x8001C4A4` | Reset cursor to `(0, 0)` without clearing |
| `$S<hex>` | `0x8001C558` | Set shadow color index |
| `&<byte>` | `0x8001C430` | **Literal escape:** draws the next byte verbatim without control-code interpretation |
| **`,` (`0x2C`)** | `0x8001C3D8` | **CRITICAL GOTCHA: Pauses 30 frames (`jal 0x80020F28(0x1E)`)!** Literal English commas MUST be escaped (`&,`) or `,` must be remapped in Phase 5! |
| `@` (`0x40`) | `0x8001C3B0` | Newline (`cursor_x = 0`, `cursor_y += line_height`); also choice separator in `0x8001D188` |
| `[` / `]` | `0x8001C360`/`374` | Enable / disable flag `0x8000` (8px space mode) |
| `{` / `}` | `0x8001C388`/`39C` | Enable / disable flag `0x4000` (converts ASCII `'0'..'9'` to fullwidth 12px `０..９` via `+0x821F`; spaces = 12px) |
| `_` (`0x5F`) | `0x8001C3C8` | Wait for button press (`jal 0x8001D998`, draws flashing `0x1F` arrow via `0x8001C020`) |

Also note: `0x8001D188` (menu choice selector) splits a string on `@` (`0x40`) into choice rows (stepping over 2-byte Shift-JIS pairs properly at `0x8001D22C..0x8001D248`).

## 3. Text Ranges & Pointer Formats (verified: full scan + disassembly)

### A. `SLPS_005.78` (EXE — identical across all 3 discs)
Two string regions, referenced via MIPS `lui`/`addiu` pairs and pointer tables:
1. **`.rdata` (`0x800101BC..0x80011F5F`, ~244 strings):** CD/disc-swap messages (note: `0x800101CC` is the magic `DISK.ID` comparison string — do NOT translate!), 15 stage titles, option/item descriptions, title/options menu labels, 55 movie titles, 15 BGM titles, character/glossary index lists, memory card prompts, in-battle command menus, combat popups (`$C#Fｸﾘﾃｨｶﾙ!`, `$C#Aﾀﾞﾒｰｼﾞ#F%3d`, etc.).
2. **`.sdata` (`0x80067CC0..0x80067F62`, ~43 translatable strings):** Terrain names (`山`, `湖`, `遺跡`, `平地`, `宇宙`, `ｸﾚｰﾀｰ`, etc.), map regions (`地球`, `月面`, `金星`, `要塞`), altitude/domain labels (`地`, `空`, `海` via `0x80053E94..0x80053E9C`), option short names (`ﾘﾍﾟｱｱｰﾑ`, `ﾁｪｲｻｰ`, `ﾊﾞﾘｱ`, `ﾃﾞｺｲ`, `ECM`), faction/glossary headers (`イクト`, `ラビス`, `シアゾ`, `ガスク`, `エレン`, `葵財閥`), `攻撃*%d`, `EXP+%d`, ` MISS!`. Also contains `sprintf` format strings (`%3d/%3d`, `%-16s`, `bu00:`, `;1`) that must stay intact.

### B. `TALK/TALK.BPE` (25 `"TAK\0"` scripts, 1,198 string instructions — verified: 100% bytecode walk)
Every non-empty entry in `TALK.BPE` is a `"TAK\0"` bytecode file:
- **Header (`0x000..0x207`, 520 bytes):**
  - `0x00..0x03`: `"TAK\0"`
  - `0x04..0x05`: `u16 total_size` (must equal file length)
  - `0x06..0x07`: `u16 event_count` (metadata)
  - `0x08..0x207`: `u16 entry_offsets[256]` (event ID `0..255` -> byte offset into file, `0` = unused)
- **Bytecode stream (`0x208..total_size`, verified at `0x8001E2A8..0x8001E4A8`):**
  - `op == 0x00`: **1-byte** end-of-event sentinel (`pos += 1`, no length byte).
  - `op in 0x01..0x4D`: variable-length instruction:
    - `byte 0`: `op` (index into 78-entry handler table at `0x80053B20`, 8 bytes/entry: `{ u32 fn_ptr, u32 flags }`)
    - `byte 1`: `len` (total byte length of instruction, **u8 max 255 bytes!**)
    - `byte 2`: `argc = byte2 & 0x1F` (0..31 arguments)
    - `mask_bytes = (argc + 7) // 8`
    - `var_mask[mask_bytes]`, then `byte_mask[mask_bytes]` (MSB-first bit `i`: `0x80 >> (i & 7)`)
    - Arguments: for each `i`, 1 byte if `byte_mask` bit set else 2 bytes LE — **EXCEPT** when `i == argc - 1` and `(flags & 0x80) != 0`, the last argument is an **inline NUL-terminated string**!
- **All 3 string-bearing opcodes (bit `0x80` set in `0x80053B20`):**
  - `0x1C` (`0x8001FA00`, 1,143 uses): `print(str)` — dialogue / narration / bio / glossary text
  - `0x1F` (`0x8001FA7C`, 32 uses): `choice(target0, ..., targetN-1, "@-separated choices")`
  - `0x4B` (`0x80020A30`, 23 uses): `choice_var(var, target0, ..., targetN-1, "@-separated choices")`
- **All 16 jump/call opcodes (verified by xref to `0x8001DC38`/`DFBC`/`DE00`/`E078`):**
  - `0x02` (`goto(t)`), `0x03` (`call(t)`), `0x04` (`goto_script(id, t)`), `0x05` (`call_script(id, t)`), `0x09..0x0C` (flag branches), `0x14..0x19` (comparison branches, arg 2), `0x1F` (args `0..argc-2`), `0x4B` (args `1..argc-2`).
  - A target `< 0x100` indexes `entry_offsets[target]`; a target `>= 0x100` is a **direct byte offset** inside the script and MUST be relocated when any instruction changes length!
- **Script index map:**
  - `000..014`: Stages 1–15 dialogue (846 string instructions)
  - `015` & `019`: Leftover retail-preview/demo scripts (57 strings; check reachability in Phase 2/4)
  - `017`: Pre-stage menu (`オープニングを見る@出撃直前から始める`, prep menu — 4 strings)
  - `018` & `028`: Leftover developer debug menus (112 strings)
  - `020`: Unit/stat setup script (0 strings)
  - `021` & `022`: Options Movie/BGM dispatch tables (0 strings)
  - `023`: Character Bios (`キャラクター紹介`, 99 strings)
  - `024`: Glossary (`用語解説`, 100 strings)

### C. Fixed-Record Data Tables in `ETC/` (verified: binary layout + loader xrefs)
| File | Size | Record Size × Count | Name Field | Encoding |
|---|---:|---|---|---|
| `ETC/MACH.BIN` | 4,092 B | 44 B × 93 (84 active; 9 dummy `'_'` slots) | `rec[0x00..0x11]` (18 B, NUL-padded) | Shift-JIS |
| `ETC/PILOT.BIN` | 1,536 B | 32 B × 48 (46 active; rec 0 & 47 empty) | `rec[0x00..0x11]` (18 B, NUL-padded) | Shift-JIS |
| `ETC/WEAPON.BIN` | 3,196 B | 34 B × 94 (93 active; rec 0 dummy `'_'`) | `rec[0x00..0x11]` (18 B, NUL-padded) | **Half-width katakana (JIS X 0201) + ASCII** (except rec 90 & 93: Shift-JIS `時空砲`) |

**Note:** Never zero past byte `0x11` in any record — bytes `0x12+` hold unit/pilot/weapon stats and flags. All three files contain 0 unexplained text outside `rec[0x00..0x11]`, and no text exists in `MAP/*.QMP`, `BGM/*.PAC`, or `ZMOV/*.BIN`.

## 4. Phase 5 English Engine & Buffer Findings (verified: disassembly + `watch.lua` + `--debugger` boot)

- **Verified free high RAM:** `watch.lua --var SPAN=1` after boot (`FROM=500`) proved zero writes across `0x801D8000..0x801FAFFF`. Region 2 is expanded from `272 KB` to `336 KB` (`WALL.BPE` `0x30000`, `TALK.BPE` `0x20000`, `WEAPON.BPE` `0x4000`, ending Region 4 at `0x801D8AD0`). Extended `ETC/FONT8.DAT` loads directly to `0x801E0000` (exact ISO9660 size via `cd_load(..., -1)`) holding: patched 8×8 `FONT8.DAT` (`0x801E0000`), `vwf12` widths/bitmaps (`0x801E0800..0x801E10FF`), `vwf8` widths/bitmaps (`0x801E1100..0x801E15FF`), MIPS VWF engine code (`0x801E1600..0x801E2FFF`), and relocated EXE string pool (`0x801E3000..0x801F7FFF`).
- **Comma pause remap:** In jump table `0x80010618`, `,` (`0x2C`) now routes to `0x8001C600` (normal glyph) and `|` (`0x7C`) routes to `0x8001C3D8` (30-frame `{pause}`).
- **Inline fixed-length copies & `sprintf` stack buffers in EXE (enforced in `tools/insert.py`):**
  - 11 inline `lwl`/`lwr` copies (`exe_800101BC` 14 B, `101E8` 30 B, `117F8` 24 B Shift-JIS PS1 save title, `11828` 14 B, `11838` 24 B, `11854` 28 B, `11874` 26 B, `11890` 42 B, `118BC` 24 B, `118F4` 14 B, `11904` 81 B) — kept in-place within `orig_len`.
  - `exe_80011C88` (`0x8002F8EC`, originally 9-byte `lw/lw/lb` copy into 16-byte `0x68($sp)`): patched to `strcpy`, capped at 15 B.
  - `exe_80011C94` (`0x8002F938`, `sprintf` into 80-byte `0x18($sp)..0x67($sp)`): capped at 60 B (leaving room for `%s` up to 15 B).
- **Widened menus (`asm/vforce_en.asm`):** Unit Action (`0x8002F89C`: `40→64 px`), Map System (`0x8002FD74/7C`: `x 40→24`, `w 24→72 px`), Map Option list (`0x8002967C`: `80→104 px`), `win[6]` Unit Select (`0x80053B14`: `x 200→184`, `w 96→112 px`).

