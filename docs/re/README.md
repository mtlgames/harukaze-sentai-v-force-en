# Reverse-engineering notes

One file per subsystem. Every finding is marked **verified** (with proof) or **guess** (with reason).
Addresses are for the retail Japanese dump in `rom.sha1` (`SLPS_005.78` / `.79` / `.80`, which are byte-identical).

| File | Covers | State |
|---|---|---|
| [discs-and-memory.md](discs-and-memory.md) | 3-disc file map, PS-X EXE header, `$gp`, RAM regions, load buffers, free space, `DISK.ID` check | verified |
| [compression.md](compression.md) | `.BPE` archive container, `"BPEver@\0"` header + checksum, Philip Gage BPE codec | verified |
| [text-and-font.md](text-and-font.md) | Shift-JIS / HWK encoding, `FONT8`/`FONT12` renderer, control codes, EXE strings, `TAK\0` VM, `MACH`/`PILOT`/`WEAPON` tables | verified |
| [graphics.md](graphics.md) | Graphics-text survey of every image/tile asset (`WALL`, `WALL2`, `STS_BG`, `PARTS`, `EFFECT`, etc.) and formats | verified |
| [movies.md](movies.md) | `VF*.STR` anime FMVs (58 movies), `BTL.STR`, `CVOICE.XA`, MDEC player, OP/ED credits, runtime subtitle hook | verified |
