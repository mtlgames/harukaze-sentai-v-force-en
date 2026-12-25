# Save File Layout (`BISLPS-00578V-FORCE`)

Verified by disassembling `0x8002CB00` (slot verifier), `0x8002CC2C` (slot saver), `0x8002CE94` (global block saver), `0x8002DC48` (data load), and `0x80020CA0..0x80020F24` (flag/var accessors), and confirmed against in-game written `memcard1.mcd` files.

## PS1 Memory Card Container (`.mcd`, 131,072 bytes = 16 × 8 KB blocks)

- **Block 0 (`0x0000..0x1FFF`):** Standard PS1 memory card directory (128-byte frames, each with byte `0x7F` = XOR of bytes `0x00..0x7E`).
  - Frame 1 (`0x0080..0x00FF`): Directory entry for Block 1 (`state = 0x51`, size `0x2000`, filename `BISLPS-00578V-FORCE`).
- **Block 1 (`0x2000..0x3FFF`, `0x2000` bytes):** The game's single-block save file (loaded into RAM at `*(u32*)0x80068110`).

## Checksum Algorithm (`sum16`)

Used identically for the global block, all 10 save slots, and the suspend block (`0x8002CB30`, `0x8002CD54`, `0x8002CF60`):

```python
def sum16(buf: bytes) -> int:
    prev = 1
    total = 0
    for b in buf:
        total = (total + prev * b) & 0xFFFFFFFF
        prev = b
    return total & 0xFFFF
```

## Internal Layout of Block 1 (`0x0000..0x1FFF` relative to `0x2000`)

| Offset | Size | RAM Addr | Description |
|---|---:|---|---|
| `0x0000..0x01FF` | `0x200` | — | PS1 save header (`"SC"`, Shift-JIS title, CLUT, 3×128 B icon frames) |
| `0x0200..0x027F` | `0x080` | `0x8006F664` | **Global / System block** |
| `0x0200..0x021F` | `0x020` | `0x8006F664` | Global flags `0x200..0x2FF` (256 bits, MSB-first: `0x80 >> (bit & 7)`) |
| `0x0220..0x027D` | `0x05E` | `0x8006F684` | Global vars `0x80..` (`u16 LE`; **`0x0222` = var `0x81` max stage unlocked**, controls Options Movie/BGM/Bio/Glossary unlocks) |
| `0x027E..0x027F` | `0x002` | — | `u16 LE` `sum16` checksum of `0x0200..0x027D` |
| `0x0280..0x117F` | `0xF00` | — | **10 Save Slots** (`10 × 0x180` bytes): slot `0` = Suspend slot, slots `1..9` = FILE 1..FILE 9 |
| `0x1180..0x1C79` | `0xAFA` | — | **Mid-battle Suspend Data** (`0xAF8` bytes data + `u16 LE` `sum16` checksum at `0x1C78..0x1C79`) |
| `0x1C7A..0x1FFF` | `0x386` | — | Unused padding (`0x00`) |

## Per-Slot Layout (`slot_off = 0x280 + slot * 0x180`, size `0x180` = 384 bytes)

Copied directly to/from `0x8007F788..0x8007F8FF` (`0x178` bytes) on load/save.

| Rel Offset | Size | RAM Addr | Description |
|---|---:|---|---|
| `+0x000..+0x03F` | `0x040` | `0x8007F788` | Story/stage flags `0x000..0x1FF` (512 bits, MSB-first). Flag `0x64` (`+0x00C` bit `0x08`) = stage opening seen (enables skip-opening prompt). |
| `+0x040..+0x13F` | `0x100` | `0x8007F7C8` | Game variables `0x00..0x7F` (`128 × u16 LE`): |
| `+0x0C8..+0x0E3` | `0x01C` | `0x8007F850` | Vars `0x44..0x51`: Pilot levels (14 pilots) |
| `+0x0E4..+0x0FF` | `0x01C` | `0x8007F86C` | Vars `0x52..0x5F`: Pilot kill counts / EXP (14 pilots) |
| `+0x10A..+0x10F` | `0x006` | `0x8007F892` | Vars `0x65..0x67`: Total turns (`0x65`), stage turns (`0x66`), turn counter (`0x67`) |
| `+0x140..+0x15D` | `0x01E` | `0x8007F8C8` | Unit/stage metadata |
| **`+0x15E`** | `0x001` | **`0x8007F8E6`** | **Current Stage Number (`1..15`; `0` = empty slot)** |
| `+0x15F..+0x177` | `0x019` | `0x8007F8E7` | Loaded script / map / BGM / action counters |
| `+0x178..+0x17D` | `0x006` | — | Reserved padding (`0x00`) |
| **`+0x17E..+0x17F`** | `0x002` | — | **`u16 LE` `sum16` checksum of `+0x000..+0x17D` (`0x17E` bytes)** |
