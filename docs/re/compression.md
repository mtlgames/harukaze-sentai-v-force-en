# Compression & Archive Formats

## 1. `.BPE` Archive Container (verified: all 7 archives unpacked + `0x80017344` & `0x8001DBC8` disassembly)

All seven `.BPE` files (`TALK/TALK.BPE`, `ETC/FACE.BPE`, `ETC/STS_BG.BPE`, `ETC/UNIT.BPE`, `ETC/WEAPON.BPE`, `WALL/WALL.BPE`, `WALL/WALL2.BPE`) use the same directory table format:

- Header starts at offset `0x00`: array of `(u32 offset, u32 size)` pairs (8 bytes per entry).
- Entry count = `first_offset / 8` (except `WALL2.BPE`, where `first_offset = 0x800` and entries stop at `(0, 0)` after 30 entries = `0xF0` bytes).
- Empty slots have `size == 0` (e.g., 4 empty slots in `TALK.BPE`, 37 in `UNIT.BPE`).
- **Alignment:**
  - All RAM-resident `.BPE` archives (`TALK`, `FACE`, `STS_BG`, `UNIT`, `WEAPON`, `WALL`) align each entry's offset to **4 bytes**.
  - **`WALL/WALL2.BPE` aligns every entry offset to `0x800` (2048-byte CD sector boundary)** because `0x80017344` reads only the 240-byte header and streams individual entries from CD via `0x800191D0(file, buf, offset, size)`.

| Archive | Total Size | Entries (Non-empty) | Decompressed Total | Payload Format |
|---|---:|---:|---:|---|
| `TALK/TALK.BPE` | 86,500 B | 29 (25) | 143,790 B | `"TAK\0"` scripts |
| `ETC/FACE.BPE` | 199,840 B | 52 (52) | 361,088 B | 80×80 8bpp PS1 TIM |
| `ETC/STS_BG.BPE` | 16,564 B | 6 (6) | 30,976 B | `"BG0\0"` 40×30 4bpp tilemap |
| `ETC/UNIT.BPE` | 58,876 B | 92 (55) | 138,160 B | `"SPR\0"` 80×52 4bpp sprite |
| `ETC/WEAPON.BPE` | 15,560 B | 32 (32) | 41,984 B | 32B CLUT + 64×40 4bpp icon |
| `WALL/WALL.BPE` | 173,624 B | 7 (7) | 522,720 B | 8bpp PS1 TIM (320×240 / 304×128 / 400×240) |
| `WALL/WALL2.BPE` | 724,992 B | 30 (30) | 2,320,320 B | 320×240 8bpp PS1 TIM |

## 2. `"BPEver@\0"` Compressed Chunk Format (verified: `0x8002B4D8` & `0x8002B29C` disassembly + 207/207 entries decompressed + 4/4 compressor roundtrips)

Each non-empty entry in a `.BPE` archive is a Philip Gage (1994) Byte Pair Encoding stream with a 24-byte header:

```
0x00..0x07  char[8]  magic = "BPEver@\0"
0x08..0x0B  u32      decompressed_size
0x0C..0x0F  u32      compressed_size  (payload bytes after this 24-byte header)
0x10..0x11  u16      block_size       (always 0x2000 = 8192)
0x12..0x13  u16      num_blocks
0x14..0x15  u16      reserved         (0)
0x16..0x17  u16      header_checksum
0x18..      u8[]     num_blocks consecutive BPE blocks
```

### Header Checksum (`0x8002B514..0x8002B55C`)
Over the first 22 bytes (`hdr[0..21]`):
```python
total = 0
for i, b in enumerate(hdr[:22]):
    rot = i & 7
    val = ((b << rot) | (b >> (8 - rot))) & 0xFF if rot else b
    total = (total + ((val + 1) & 0xFF)) & 0xFFFF
assert total == u16(hdr[22:24])
```
`0x8002B4D8` returns 0 (failure) if the checksum does not match.

### Block Codec (`0x8002B29C..0x8002B4D4`)
Each block decodes independently:
1. Initialize `left[0..255] = 0..255`, `right[0..255] = 0`.
2. Decode RLE pair table for `c = 0..255`:
   - Read byte `b`.
   - If `b > 127`: `c += b - 127`; `b = 0`. If `c == 256`, stop.
   - Repeat `b + 1` times: `left[c] = next_byte()`; if `left[c] != c`, `right[c] = next_byte()`; `c += 1`.
3. Read little-endian `u16 size` (number of encoded bytes in this block).
4. Stack-expand (`stack[64]` at `0x200($sp)`): pop from stack if non-empty else read next byte (stopping when `size == 0` and stack empty). If `ch == left[ch]`, emit `ch`; else push `right[ch]` then `left[ch]`.

### Verification Results
- **Decompression:** All 207 non-empty entries across all 7 `.BPE` archives passed header checksum, exact `compressed_size` consumption, and exact `decompressed_size` output.
- **Recompression:** Prototype greedy Python BPE encoder roundtripped `TALK[0]`, `TALK[10]`, `STS_BG[0]`, and `WALL[1]` cleanly in 0.04–0.17 s each (byte-for-byte identical after decompress).

## 3. `ETC/EFFECT.PAC` Container (verified: `0x80024984` disassembly)
Same `(u32 offset, u32 size)` directory format (16 entries, `first_offset = 0x80`), uncompressed `"SPR\0"` sprite entries (see [graphics.md](graphics.md)).
