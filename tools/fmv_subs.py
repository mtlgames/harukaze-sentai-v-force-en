"""Compile script/fmv/VF*.json timed subtitles into a compact binary table for the PS1 MDEC overlay.

The compiled blob is appended to extended ETC/FONT8.DAT (loaded once at boot to 0x801E0000) and stays
resident across disc swaps, so all 57 voiced/credited movies across Discs 1-3 work with zero CD I/O
during MDEC streaming and zero modification to any .STR file.

Binary layout (little-endian):
  Header:
    u32 magic = 0x53425553 ("SUBS")
    u32 num_movies = 71 (indices 0..70; movie_id = 1..70 for VF001..VF070)
    u32 movie_off[71]   (byte offset from table start to movie's card list, or 0 if silent)

  Per-movie card list (sorted by start_frame, terminated by u16 0xFFFF):
    u16 start_frame     (inclusive, 1-based STR frameCount at 15.0 fps)
    u16 end_frame       (exclusive, 1-based STR frameCount at 15.0 fps)
    u32 lines_off       (byte offset from table start to the card's line block)

  Per-card line block:
    u8  nlines          (1..5)
    Repeated nlines times:
      u8  strip_x_half  (even VRAM pixel X // 2; actual pixel X = strip_x_half * 2)
      u8  strip_y       (VRAM pixel Y of top row of 14-row strip; glyph y0 = strip_y + 1)
      u8  strip_w_half  (even strip width in pixels // 2; actual width = strip_w_half * 2)
      u8  text_dx       (pixel offset of first glyph inside strip, >= 2)
      u8  text_len      (ASCII byte count)
      u8  text[text_len]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

import font as font_mod

MAGIC = b"SUBS"
NUM_MOVIES = 71  # indices 0..70 (VF001..VF070)
FPS = 15.0
FRAME_W = 320
FRAME_H = 240
LINE_PITCH = 15
STRIP_H = 14  # covers VWF12 ink rows 1..10 with +-2px outline (-1..12)
SUB_BOTTOM_Y0 = 212  # 1-line bottom subtitle y0 (2-line uses 197, 212)
CREDIT_TOP_Y0 = 14   # top credit block line 0 y0 (up to 5 lines: 14, 29, 44, 59, 74)
MAX_STRIP_W = 296    # 296 * 3 * 14 = 12,432 B <= 64 KB GPU_RING


@dataclass(frozen=True)
class CompiledLine:
    strip_x: int
    strip_y: int
    strip_w: int
    text_dx: int
    text: str


@dataclass(frozen=True)
class CompiledCard:
    entry_id: str
    box: str
    start_frame: int
    end_frame: int
    lines: tuple[CompiledLine, ...]


def _split_entry_cards(entry: dict) -> list[tuple[float, float, list[str]]]:
    """Split an entry on {clr} into timed cards proportional to visible text length."""
    en = entry.get("en", "")
    if not en.strip():
        return []
    start = float(entry["start"])
    end = float(entry["end"])
    if end <= start:
        raise ValueError(f"{entry['id']}: end ({end}) <= start ({start})")

    raw_cards = en.split("{clr}")
    if len(raw_cards) == 1:
        return [(start, end, raw_cards[0].split("{nl}"))]

    weights = [max(1, len(c.replace("{nl}", " ").strip())) for c in raw_cards]
    total_w = sum(weights)
    out: list[tuple[float, float, list[str]]] = []
    acc = 0
    for idx, (card_txt, w) in enumerate(zip(raw_cards, weights)):
        t0 = start + (end - start) * (acc / total_w)
        acc += w
        t1 = end if idx == len(raw_cards) - 1 else start + (end - start) * (acc / total_w)
        out.append((t0, t1, card_txt.split("{nl}")))
    return out


def _layout_lines(lines: list[str], box: str, entry_id: str) -> tuple[CompiledLine, ...]:
    """Compute centered even-aligned VRAM strip geometry for each line of a card."""
    if not lines:
        raise ValueError(f"{entry_id}: empty card")
    if box == "fmv_sub":
        if len(lines) > 2:
            raise ValueError(f"{entry_id}: fmv_sub has {len(lines)} lines (max 2)")
        base_y0 = SUB_BOTTOM_Y0 - (len(lines) - 1) * LINE_PITCH
    elif box == "fmv_credit":
        if len(lines) > 5:
            raise ValueError(f"{entry_id}: fmv_credit has {len(lines)} lines (max 5)")
        base_y0 = CREDIT_TOP_Y0
    else:
        raise ValueError(f"{entry_id}: unknown FMV box {box!r}")

    out: list[CompiledLine] = []
    for idx, line in enumerate(lines):
        if any(not (0x20 <= ord(ch) <= 0x7E) for ch in line):
            bad = [ch for ch in line if not (0x20 <= ord(ch) <= 0x7E)]
            raise ValueError(f"{entry_id}: non-ASCII characters in FMV line: {bad!r}")
        px_w = font_mod.vwf12_width(line)
        if px_w > 288:
            raise ValueError(f"{entry_id}: line {idx + 1} width {px_w}px > 288px ({line!r})")
        if len(line) > 255:
            raise ValueError(f"{entry_id}: line {idx + 1} exceeds 255 bytes")

        # Center text inside 320px frame, align strip_x and strip_w to even pixels (24-bit VRAM: 2px = 3 halfwords)
        text_x = (FRAME_W - px_w) // 2
        strip_x = max(0, (text_x - 2) & ~1)
        text_dx = text_x - strip_x
        assert text_dx >= 2, f"{entry_id}: text_dx={text_dx} < 2"
        strip_w = ((text_dx + px_w + 3) + 1) & ~1
        if strip_x + strip_w > FRAME_W:
            strip_x = max(0, (FRAME_W - strip_w) & ~1)
            text_dx = text_x - strip_x
        if strip_w > MAX_STRIP_W or strip_x + strip_w > FRAME_W:
            raise ValueError(f"{entry_id}: strip [{strip_x}..{strip_x + strip_w}) out of bounds")

        y0 = base_y0 + idx * LINE_PITCH
        strip_y = y0 - 1  # VWF12 ink rows 1..10 + +-2px outline -> rows y0-1 .. y0+12 (14 rows)
        if strip_y < 0 or strip_y + STRIP_H > FRAME_H:
            raise ValueError(f"{entry_id}: strip_y={strip_y} out of 240px frame")

        out.append(CompiledLine(strip_x=strip_x, strip_y=strip_y, strip_w=strip_w, text_dx=text_dx, text=line))
    return tuple(out)


def compile_movies(fmv_dir: Path | None = None) -> dict[int, list[CompiledCard]]:
    """Load all script/fmv/VF*.json files and return {movie_id: [CompiledCard, ...]}."""
    sdir = fmv_dir or (ROOT / "script" / "fmv")
    movies: dict[int, list[CompiledCard]] = {}

    for path in sorted(sdir.glob("VF*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        movie_id = int(path.stem[2:])
        if not (1 <= movie_id < NUM_MOVIES):
            raise ValueError(f"{path.name}: movie_id {movie_id} out of range 1..{NUM_MOVIES - 1}")

        by_box: dict[str, list[CompiledCard]] = {"fmv_sub": [], "fmv_credit": []}
        for entry in doc["entries"]:
            box = entry["box"]
            if box not in by_box:
                raise ValueError(f"{entry['id']}: unexpected box {box!r}")
            for t0, t1, lines in _split_entry_cards(entry):
                sf = max(1, round(t0 * FPS) + 1)
                ef = max(sf + 1, round(t1 * FPS) + 1)
                if ef >= 0xFFFF:
                    raise ValueError(f"{entry['id']}: end_frame {ef} exceeds u16 sentinel")
                # Prevent 1-frame rounding overlap within the same box slot
                prev_list = by_box[box]
                if prev_list and sf < prev_list[-1].end_frame:
                    prev = prev_list[-1]
                    if prev.start_frame < sf:
                        prev_list[-1] = CompiledCard(prev.entry_id, prev.box, prev.start_frame, sf, prev.lines)
                    else:
                        sf = prev.end_frame
                        ef = max(sf + 1, ef)
                laid_out = _layout_lines(lines, box, entry["id"])
                by_box[box].append(CompiledCard(entry["id"], box, sf, ef, laid_out))

        combined = sorted(by_box["fmv_sub"] + by_box["fmv_credit"], key=lambda c: (c.start_frame, 0 if c.box == "fmv_sub" else 1))
        if combined:
            movies[movie_id] = combined

    return movies


def pack_table(fmv_dir: Path | None = None) -> tuple[bytes, dict]:
    """Pack all compiled movie subtitles into the binary SUBS table loaded into RAM."""
    movies = compile_movies(fmv_dir)

    header_size = 8 + NUM_MOVIES * 4
    # Reserve space for header; append per-movie card arrays first, then line blocks.
    card_lists_blob = bytearray()
    movie_offsets = [0] * NUM_MOVIES
    card_patch_sites: list[tuple[int, CompiledCard]] = []

    for movie_id in range(1, NUM_MOVIES):
        cards = movies.get(movie_id)
        if not cards:
            continue
        # Align each movie's card list to 4 bytes for fast u32 loads on R3000
        while (header_size + len(card_lists_blob)) & 3:
            card_lists_blob.append(0)
        movie_offsets[movie_id] = header_size + len(card_lists_blob)
        for card in cards:
            site = len(card_lists_blob) + 4  # offset of u32 lines_off inside card_lists_blob
            card_lists_blob.extend(struct.pack("<HHI", card.start_frame, card.end_frame, 0))
            card_patch_sites.append((site, card))
        # Sentinel card terminator (start_frame = 0xFFFF)
        card_lists_blob.extend(struct.pack("<HH", 0xFFFF, 0))

    lines_base = header_size + len(card_lists_blob)
    lines_blob = bytearray()
    total_lines = 0

    for site, card in card_patch_sites:
        lines_off = lines_base + len(lines_blob)
        struct.pack_into("<I", card_lists_blob, site, lines_off)
        lines_blob.append(len(card.lines))
        for ln in card.lines:
            raw = ln.text.encode("ascii")
            lines_blob.extend(
                struct.pack(
                    "<BBBBB",
                    ln.strip_x // 2,
                    ln.strip_y,
                    ln.strip_w // 2,
                    ln.text_dx,
                    len(raw),
                )
            )
            lines_blob.extend(raw)
            total_lines += 1

    header = bytearray(MAGIC)
    header.extend(struct.pack("<I", NUM_MOVIES))
    for off in movie_offsets:
        header.extend(struct.pack("<I", off))

    blob = bytes(header) + bytes(card_lists_blob) + bytes(lines_blob)
    stats = {
        "movies": len(movies),
        "cards": sum(len(v) for v in movies.values()),
        "lines": total_lines,
        "bytes": len(blob),
    }
    return blob, stats


def unpack_table(blob: bytes) -> dict[int, list[tuple[int, int, list[tuple[int, int, int, int, str]]]]]:
    """Decode a packed SUBS blob back to {movie_id: [(start_f, end_f, [(sx, sy, sw, dx, text), ...])]} for tests."""
    if blob[:4] != MAGIC:
        raise ValueError(f"bad SUBS magic: {blob[:4]!r}")
    num_movies = struct.unpack_from("<I", blob, 4)[0]
    out: dict[int, list[tuple[int, int, list[tuple[int, int, int, int, str]]]]] = {}
    for m in range(1, num_movies):
        off = struct.unpack_from("<I", blob, 8 + m * 4)[0]
        if not off:
            continue
        cards = []
        pos = off
        while True:
            sf = struct.unpack_from("<H", blob, pos)[0]
            if sf == 0xFFFF:
                break
            ef, loff = struct.unpack_from("<HI", blob, pos + 2)
            pos += 8
            nlines = blob[loff]
            lpos = loff + 1
            lines = []
            for _ in range(nlines):
                sx_h, sy, sw_h, dx, tlen = struct.unpack_from("<BBBBB", blob, lpos)
                lpos += 5
                txt = blob[lpos : lpos + tlen].decode("ascii")
                lpos += tlen
                lines.append((sx_h * 2, sy, sw_h * 2, dx, txt))
            cards.append((sf, ef, lines))
        out[m] = cards
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fmv-dir", type=Path, default=ROOT / "script" / "fmv")
    ap.add_argument("--out", type=Path, default=None, help="optional output binary path")
    args = ap.parse_args(argv)
    blob, stats = pack_table(args.fmv_dir)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(blob)
    print(f"packed {stats['movies']} movies, {stats['cards']} cards, {stats['lines']} lines -> {stats['bytes']} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
