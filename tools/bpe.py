"""Philip Gage BPE ("BPEver@\\0") codec and .BPE / .PAC archive packer for Harukaze Sentai V-Force (PS1).

Verified against disassembly at 0x8002B4D8 (header + checksum), 0x8002B29C (block decoder, 64-byte stack),
0x80017344 / 0x8001DBC8 (.BPE directory loaders), and 0x80024984 (EFFECT.PAC loader).
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import struct
from typing import Iterable, Sequence

BPE_MAGIC = b"BPEver@\x00"
DEFAULT_BLOCK_SIZE = 0x2000
DEFAULT_MAX_CHARS = 200
DEFAULT_THRESHOLD = 3
PS1_STACK_LIMIT = 64  # stack[64] at 0x200($sp) in 0x8002B29C

# Fixed runtime load buffer caps from docs/re/discs-and-memory.md (bytes)
ARCHIVE_LIMITS: dict[str, int] = {
    "TALK/TALK.BPE": 0x15800,
    "ETC/FACE.BPE": 0x31000,
    "ETC/STS_BG.BPE": 0x4800,
    "ETC/UNIT.BPE": 0xF000,
    "ETC/WEAPON.BPE": 0x4000,
    "WALL/WALL.BPE": 0x2A800,
}
TAK_DECOMP_LIMIT = 0x4000
SECTOR_ALIGN = 0x800
WORD_ALIGN = 4


def header_checksum(hdr22: bytes) -> int:
    """Compute the 16-bit header checksum verified at 0x8002B514..0x8002B55C."""
    if len(hdr22) != 22:
        raise ValueError(f"expected 22 header bytes, got {len(hdr22)}")
    total = 0
    for i, b in enumerate(hdr22):
        rot = i & 7
        val = ((b << rot) | (b >> (8 - rot))) & 0xFF if rot else b
        total = (total + ((val + 1) & 0xFF)) & 0xFFFF
    return total


def decompress(chunk: bytes) -> bytes:
    """Decompress a single 'BPEver@\\0' compressed chunk, verifying header, checksum, size, and stack depth."""
    if len(chunk) < 24:
        raise ValueError(f"BPE chunk too short ({len(chunk)} bytes)")
    magic, dec_sz, cmp_sz, blk_sz, num_blks, reserved, csum = struct.unpack_from("<8sIIHHHH", chunk, 0)
    if magic != BPE_MAGIC:
        raise ValueError(f"bad BPE magic: {magic!r}")
    want_csum = header_checksum(chunk[:22])
    if csum != want_csum:
        raise ValueError(f"bad BPE checksum: 0x{csum:04X}, expected 0x{want_csum:04X}")
    if cmp_sz + 24 != len(chunk):
        raise ValueError(f"BPE compressed_size mismatch: header says {cmp_sz}+24, chunk is {len(chunk)} bytes")
    if reserved != 0:
        raise ValueError(f"unexpected non-zero BPE reserved field: {reserved}")

    pos = 24
    out = bytearray()
    for blk_idx in range(num_blks):
        left = list(range(256))
        right = [0] * 256
        c = 0
        while c < 256:
            b = chunk[pos]
            pos += 1
            if b > 127:
                c += b - 127
                b = 0
            if c == 256:
                break
            for _ in range(b + 1):
                left[c] = chunk[pos]
                pos += 1
                if left[c] != c:
                    right[c] = chunk[pos]
                    pos += 1
                c += 1
        sz = struct.unpack_from("<H", chunk, pos)[0]
        pos += 2
        enc = chunk[pos : pos + sz]
        if len(enc) != sz:
            raise ValueError(f"truncated BPE block {blk_idx}: expected {sz} bytes, got {len(enc)}")
        pos += sz

        stack: list[int] = []
        idx = 0
        while idx < sz or stack:
            if stack:
                ch = stack.pop()
            else:
                ch = enc[idx]
                idx += 1
            if ch == left[ch]:
                out.append(ch)
            else:
                stack.append(right[ch])
                stack.append(left[ch])
                if len(stack) > PS1_STACK_LIMIT:
                    raise ValueError(f"BPE block {blk_idx} exceeded PS1 stack limit ({len(stack)} > {PS1_STACK_LIMIT})")

    if pos != len(chunk):
        raise ValueError(f"trailing bytes after BPE blocks: pos={pos}, len={len(chunk)}")
    if len(out) != dec_sz:
        raise ValueError(f"BPE decompressed_size mismatch: header says {dec_sz}, decoded {len(out)}")
    return bytes(out)


def _encode_pair_table(leftcode: list[int], rightcode: list[int], out: bytearray) -> None:
    """Write Philip Gage RLE pair table for codes 0..255."""
    c = 0
    while c < 256:
        if c == leftcode[c]:
            run = 1
            c += 1
            while run < 127 and c < 256 and c == leftcode[c]:
                run += 1
                c += 1
            out.append(run + 127)
            run = 0
            if c == 256:
                break
        else:
            run = 0
            c += 1
            while (run < 127 and c < 256 and c != leftcode[c]) or (
                run < 125 and c < 254 and (c + 1) != leftcode[c + 1]
            ):
                run += 1
                c += 1
            out.append(run)
            c -= run + 1
        for _ in range(run + 1):
            out.append(leftcode[c])
            if c != leftcode[c]:
                out.append(rightcode[c])
            c += 1


def compress(
    data: bytes,
    block_size: int = DEFAULT_BLOCK_SIZE,
    max_chars: int = DEFAULT_MAX_CHARS,
    threshold: int = DEFAULT_THRESHOLD,
    max_stack: int = PS1_STACK_LIMIT - 1,
) -> bytes:
    """Compress raw bytes into a valid 'BPEver@\\0' chunk respecting the PS1 decoder's 64-byte stack limit."""
    pos = 0
    n = len(data)
    blocks_out = bytearray()
    num_blocks = 0

    while pos < n:
        used_flag = [False] * 256
        used = 0
        end = pos
        while end < n and (end - pos) < block_size and used < max_chars:
            b = data[end]
            if not used_flag[b]:
                used_flag[b] = True
                used += 1
            end += 1
        buf = data[pos:end]
        pos = end

        leftcode = list(range(256))
        rightcode = [0] * 256
        # Exact peak stack depth needed when expanding symbol c from enc[]
        stack_need = [0] * 256
        free_codes = [c for c in range(255, -1, -1) if not used_flag[c]]

        for code in free_codes:
            if len(buf) < 2:
                break
            counts = Counter(zip(buf, buf[1:]))
            best_pair = None
            best_cnt = threshold - 1
            for pair, cnt in counts.items():
                if cnt <= best_cnt:
                    continue
                a, b = pair
                # Popping code pushes right(b), then left(a); left(a) expands while b sits on stack (+1).
                need = max(2, 1 + stack_need[a], stack_need[b])
                if need > max_stack:
                    continue
                if a == b:
                    cnt = buf.count(bytes((a, a)))
                    if cnt <= best_cnt:
                        continue
                best_cnt = cnt
                best_pair = pair
            if best_pair is None:
                break
            a, b = best_pair
            buf = buf.replace(bytes((a, b)), bytes((code,)))
            leftcode[code] = a
            rightcode[code] = b
            stack_need[code] = max(2, 1 + stack_need[a], stack_need[b])

        _encode_pair_table(leftcode, rightcode, blocks_out)
        blocks_out.extend(struct.pack("<H", len(buf)))
        blocks_out.extend(buf)
        num_blocks += 1

    hdr22 = struct.pack("<8sIIHHH", BPE_MAGIC, len(data), len(blocks_out), block_size, num_blocks, 0)
    return hdr22 + struct.pack("<H", header_checksum(hdr22)) + bytes(blocks_out)


def unpack_archive(data: bytes, align: int | None = None) -> tuple[list[bytes | None], int]:
    """Unpack a .BPE or EFFECT.PAC directory archive into raw entry payloads (None for empty slots).

    Returns (entries, detected_align). WALL2.BPE uses 0x800 alignment; all other archives use 4-byte alignment.
    """
    if len(data) < 8:
        raise ValueError(f"archive too short ({len(data)} bytes)")
    first_off = struct.unpack_from("<I", data, 0)[0]
    if align is None:
        if first_off == SECTOR_ALIGN and len(data) % SECTOR_ALIGN == 0:
            # Verify null-terminated directory table (WALL2.BPE style)
            align = SECTOR_ALIGN
        else:
            align = WORD_ALIGN

    entries: list[bytes | None] = []
    if align == SECTOR_ALIGN:
        i = 0
        while i * 8 + 8 <= first_off:
            off, sz = struct.unpack_from("<II", data, i * 8)
            if off == 0 and sz == 0:
                break
            entries.append(data[off : off + sz] if sz > 0 else None)
            i += 1
    else:
        if first_off % 8 != 0 or first_off > len(data):
            raise ValueError(f"invalid archive first_offset 0x{first_off:X}")
        count = first_off // 8
        for i in range(count):
            off, sz = struct.unpack_from("<II", data, i * 8)
            if sz > 0 and off + sz > len(data):
                raise ValueError(f"entry {i} out of bounds: off=0x{off:X} sz=0x{sz:X} total=0x{len(data):X}")
            entries.append(data[off : off + sz] if sz > 0 else None)

    return entries, align


def pack_archive(entries: Sequence[bytes | None], align: int = WORD_ALIGN) -> bytes:
    """Pack raw entry payloads into a .BPE or EFFECT.PAC container, matching the game's exact alignment/padding."""
    if align == SECTOR_ALIGN:
        hdr_size = SECTOR_ALIGN
        if (len(entries) + 1) * 8 > hdr_size:
            raise ValueError(f"too many entries ({len(entries)}) for 0x{hdr_size:X}-byte sector header")
    else:
        hdr_size = len(entries) * 8

    out = bytearray(hdr_size)
    pos = hdr_size
    for i, entry in enumerate(entries):
        if not entry:
            struct.pack_into("<II", out, i * 8, pos, 0)
            continue
        sz = len(entry)
        struct.pack_into("<II", out, i * 8, pos, sz)
        out.extend(entry)
        pad = (-sz) % align
        if pad:
            out.extend(b"\x00" * pad)
        pos += sz + pad
    return bytes(out)


def unpack_bpe_archive(data: bytes, align: int | None = None) -> tuple[list[bytes | None], int]:
    """Unpack and decompress every non-empty entry in a .BPE archive."""
    raw_entries, detected = unpack_archive(data, align=align)
    dec_entries = [decompress(e) if e is not None else None for e in raw_entries]
    return dec_entries, detected


def pack_bpe_archive(entries: Sequence[bytes | None], align: int = WORD_ALIGN) -> bytes:
    """Compress every non-empty entry and pack into a .BPE archive."""
    cmp_entries = [compress(e) if e is not None else None for e in entries]
    return pack_archive(cmp_entries, align=align)


def patch_bpe_archive(
    orig_data: bytes,
    replacements: dict[int, bytes],
    *,
    align: int | None = None,
    limit: int | None = None,
) -> bytes:
    """Recompress only the entries in `replacements` (index -> uncompressed bytes), keeping untouched slots verbatim."""
    raw_entries, detected = unpack_archive(orig_data, align=align)
    for idx, raw_payload in replacements.items():
        if not (0 <= idx < len(raw_entries)):
            raise IndexError(f"archive entry index {idx} out of range (0..{len(raw_entries) - 1})")
        raw_entries[idx] = compress(raw_payload)
    rebuilt = pack_archive(raw_entries, align=detected)
    if limit is not None and len(rebuilt) > limit:
        raise ValueError(f"repacked archive size {len(rebuilt)} exceeds fixed load cap {limit} (0x{limit:X})")
    return rebuilt


def _cli(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Inspect, unpack, or repack V-Force .BPE/.PAC archives.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_un = sub.add_parser("unpack", help="Unpack a .BPE or .PAC archive into a directory")
    p_un.add_argument("archive", type=Path)
    p_un.add_argument("out_dir", type=Path)
    p_un.add_argument("--raw", action="store_true", help="Do not BPE-decompress entries (use for .PAC)")

    p_verify = sub.add_parser("verify", help="Verify container identity and BPE roundtrip on an archive")
    p_verify.add_argument("archive", type=Path)
    p_verify.add_argument("--raw", action="store_true", help="Container-only check (for .PAC)")

    args = ap.parse_args(list(argv) if argv is not None else None)
    data = args.archive.read_bytes()
    if args.cmd == "unpack":
        args.out_dir.mkdir(parents=True, exist_ok=True)
        entries, _ = unpack_archive(data) if args.raw else unpack_bpe_archive(data)
        for i, entry in enumerate(entries):
            if entry is not None:
                (args.out_dir / f"{i:03d}.bin").write_bytes(entry)
        print(f"unpacked {sum(e is not None for e in entries)}/{len(entries)} entries to {args.out_dir}")
        return 0

    raw_entries, align = unpack_archive(data)
    repacked = pack_archive(raw_entries, align=align)
    if repacked != data:
        raise SystemExit(f"{args.archive}: container repack mismatch ({len(repacked)} vs {len(data)})")
    if not args.raw:
        for i, chunk in enumerate(raw_entries):
            if chunk is None:
                continue
            dec = decompress(chunk)
            recmp = compress(dec)
            if decompress(recmp) != dec:
                raise SystemExit(f"{args.archive}[{i}]: BPE roundtrip mismatch")
    print(f"{args.archive}: ok ({sum(e is not None for e in raw_entries)}/{len(raw_entries)} entries, align={align})")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
