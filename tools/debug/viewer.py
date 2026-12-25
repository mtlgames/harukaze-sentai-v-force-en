"""In-game string viewer driver for Harukaze Sentai V-Force (PS1).

Renders any TAK script string IDs (or raw Shift-JIS/English strings) inside the game's own
dialogue or glossary text box from a cold boot, logs "TEXT <id>" for textcover.py, and
produces a contact sheet via sheet.py.

Usage:
    python -X utf8 tools/debug/viewer.py --ids 000:0,000:1,014:0,023:0,024:0 --out work/qa/viewer_test
    python -X utf8 tools/debug/viewer.py --script 000 --start 0 --count 10 --box dialogue --out work/qa/viewer_s0
    python -X utf8 tools/debug/viewer.py --script 024 --start 0 --count 8 --box glossary --out work/qa/viewer_g
"""
import argparse
import os
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from skill import SKILL as _SKILL  # noqa: E402

SKILL = Path(_SKILL)


def parse_tak_strings(tak_bytes: bytes) -> list[tuple[int, int, bytes]]:
    """Return [(index, offset, raw_string_bytes)] for all op 0x1C strings in a TAK script."""
    if len(tak_bytes) < 0x208 or tak_bytes[:4] != b"TAK\x00":
        raise ValueError("not a TAK\\0 script")
    sz = struct.unpack_from("<H", tak_bytes, 4)[0]
    pos = 0x208
    out = []
    idx = 0
    while pos < sz:
        op = tak_bytes[pos]
        if op == 0:
            pos += 1
            continue
        ln = tak_bytes[pos + 1]
        if op == 0x1C:
            argc = tak_bytes[pos + 2] & 0x1F
            mb = (argc + 7) // 8
            bmask = tak_bytes[pos + 3 + mb : pos + 3 + 2 * mb]
            p = pos + 3 + 2 * mb
            for a in range(argc - 1):
                p += 1 if (bmask[a >> 3] & (0x80 >> (a & 7))) else 2
            end = tak_bytes.find(0, p, pos + ln)
            if end < 0:
                end = pos + ln
            out.append((idx, pos, tak_bytes[p:end]))
            idx += 1
        pos += ln
    return out


def _bpe_decode(blob: bytes) -> bytes:
    """Decompress one Philip Gage BPE entry (24-byte 'BPEver@\\0' header + LE u16 block size)."""
    if blob[:8] != b"BPEver@\x00":
        raise ValueError("missing BPEver@ header")
    out_size = struct.unpack_from("<I", blob, 8)[0]
    p = 24
    out = bytearray()
    n = len(blob)
    while p < n and len(out) < out_size:
        left = list(range(256))
        right = [0] * 256
        c = 0
        while c < 256:
            cnt = blob[p]
            p += 1
            if cnt > 127:
                c += cnt - 127
                cnt = 0
            if c == 256:
                break
            for _ in range(cnt + 1):
                left[c] = blob[p]
                p += 1
                if c != left[c]:
                    right[c] = blob[p]
                    p += 1
                c += 1
        block_size = struct.unpack_from("<H", blob, p)[0]
        p += 2
        stack = []
        end_p = p + block_size
        while True:
            if stack:
                ch = stack.pop()
            elif p < end_p:
                ch = blob[p]
                p += 1
            else:
                break
            if ch == left[ch]:
                out.append(ch)
            else:
                stack.append(right[ch])
                stack.append(left[ch])
    return bytes(out[:out_size])


def read_iso_file_from_cue(cue_or_bin: Path, iso_path: str) -> bytes:
    """Read a file (e.g. 'TALK/TALK.BPE') straight from a Mode 2 Form 1 PS1 .cue/.bin image."""
    bin_path = cue_or_bin
    if cue_or_bin.suffix.lower() == ".cue":
        for line in cue_or_bin.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s.upper().startswith("FILE "):
                q1 = s.find('"')
                q2 = s.find('"', q1 + 1)
                name = s[q1 + 1 : q2] if q1 >= 0 and q2 > q1 else s.split()[1]
                bin_path = cue_or_bin.parent / name
                break
    f = bin_path.open("rb")
    try:
        def read_sec(lba: int) -> bytes:
            f.seek(lba * 2352 + 24)  # Mode 2 Form 1 user data starts at byte 24
            return f.read(2048)

        pvd = read_sec(16)
        if pvd[1:6] != b"CD001":
            raise ValueError(f"{bin_path}: missing CD001 PVD")
        root_lba = struct.unpack_from("<I", pvd, 156 + 2)[0]
        root_len = struct.unpack_from("<I", pvd, 156 + 10)[0]

        def find_entry(dir_lba: int, dir_len: int, target: str) -> tuple[int, int]:
            want = target.upper()
            nsecs = (dir_len + 2047) // 2048
            for s_idx in range(nsecs):
                sec = read_sec(dir_lba + s_idx)
                pos = 0
                while pos < 2048:
                    rlen = sec[pos]
                    if rlen == 0:
                        break
                    nlen = sec[pos + 32]
                    name = sec[pos + 33 : pos + 33 + nlen].decode("ascii", errors="ignore").split(";")[0].upper()
                    if name == want:
                        elba = struct.unpack_from("<I", sec, pos + 2)[0]
                        elen = struct.unpack_from("<I", sec, pos + 10)[0]
                        return elba, elen
                    pos += rlen
            raise FileNotFoundError(f"{target} not found in {bin_path}")

        lba, length = root_lba, root_len
        for part in iso_path.strip("/").split("/"):
            lba, length = find_entry(lba, length, part)
        out = bytearray()
        nsecs = (length + 2047) // 2048
        for s_idx in range(nsecs):
            out.extend(read_sec(lba + s_idx))
        return bytes(out[:length])
    finally:
        f.close()


def load_tak(script_idx: int, rom_path: Path, talk_dir: Path | None, talk_bpe: Path | None) -> bytes:
    """Load TAK script: from --rom's TALK/TALK.BPE first (so rebuilt ROMs are always reflected)."""
    if rom_path.exists():
        bpe_bytes = read_iso_file_from_cue(rom_path, "TALK/TALK.BPE")
        off, comp_len = struct.unpack_from("<II", bpe_bytes, script_idx * 8)
        return _bpe_decode(bpe_bytes[off : off + comp_len])
    if talk_bpe and talk_bpe.exists():
        return _bpe_decode(_extract_bpe_blob(talk_bpe, script_idx))
    if talk_dir and (talk_dir / f"{script_idx:03d}.bin").exists():
        return (talk_dir / f"{script_idx:03d}.bin").read_bytes()
    raise FileNotFoundError(f"cannot locate TAK script {script_idx:03d}")


def _extract_bpe_blob(bpe_path: Path, entry_idx: int) -> bytes:
    data = bpe_path.read_bytes()
    off, comp_len = struct.unpack_from("<II", data, entry_idx * 8)
    return data[off : off + comp_len]


def lua_bytes_literal(b: bytes) -> str:
    return '"' + "".join(f"\\{x:03d}" for x in b) + '"'


def write_batch_lua(path: Path, items: list[tuple[str, str, bytes]]) -> None:
    lines = ["return {"]
    for hex_id, tag, raw in items:
        lines.append(f'  {{ id = "{hex_id}", tag = "{tag}", bytes = {lua_bytes_literal(raw)} }},')
    lines.append("}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", default=str(ROOT / "build" / "vforce_en_disc1.cue"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--box", choices=["dialogue", "glossary"], default="dialogue")
    ap.add_argument("--ids", help="comma-separated SCRIPT:IDX specs, e.g. 000:0,000:1,024:0")
    ap.add_argument("--script", type=int, help="TAK script index 0..28")
    ap.add_argument("--start", type=int, default=0, help="start string index in --script")
    ap.add_argument("--count", type=int, default=8, help="number of strings from --script")
    ap.add_argument("--text", action="append", default=[], help="raw UTF-8/Shift-JIS string to show directly")
    ap.add_argument("--talk-dir", default=str(ROOT / "work" / "unpack" / "bpe_dec" / "TALK_TALK"))
    ap.add_argument("--talk-bpe", default=str(ROOT / "work" / "unpack" / "disc1" / "tree" / "TALK" / "TALK.BPE"))
    ap.add_argument("--frames", type=int, default=0, help="override frame budget (0 = auto)")
    ap.add_argument("--sheet", action="store_true", default=True)
    a = ap.parse_args(argv)

    talk_dir = Path(a.talk_dir) if a.talk_dir else None
    talk_bpe = Path(a.talk_bpe) if a.talk_bpe else None
    cache: dict[int, list[tuple[int, int, bytes]]] = {}

    def get_strings(sc: int):
        if sc not in cache:
            cache[sc] = parse_tak_strings(load_tak(sc, Path(a.rom), talk_dir, talk_bpe))
        return cache[sc]

    items: list[tuple[str, str, bytes]] = []
    if a.ids:
        for spec in a.ids.split(","):
            sc_s, idx_s = spec.strip().split(":")
            sc, idx = int(sc_s), int(idx_s)
            rows = get_strings(sc)
            _, off, raw = rows[idx]
            hex_id = f"{(sc << 16) | off:06X}"
            items.append((hex_id, f"t{sc:03d}_{idx:03d}", raw))
    elif a.script is not None:
        rows = get_strings(a.script)
        for idx, off, raw in rows[a.start : a.start + a.count]:
            hex_id = f"{(a.script << 16) | off:06X}"
            items.append((hex_id, f"t{a.script:03d}_{idx:03d}", raw))

    for i, txt in enumerate(a.text):
        raw = txt.encode("cp932")
        items.append((f"FF{i:04X}", f"custom_{i:02d}", raw))

    if not items:
        ap.error("provide --ids, --script, or --text")

    out_dir = Path(a.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    batch_lua = out_dir / "batch.lua"
    write_batch_lua(batch_lua, items)

    frames = a.frames or (4000 + len(items) * 180)
    cmd = [
        sys.executable, "-X", "utf8", str(SKILL / "scripts" / "emu.py"),
        a.rom, "--out", str(out_dir),
        "--script", str(ROOT / "tools" / "debug" / "string_viewer.lua"),
        "--var", f"VIEW_FILE={str(batch_lua).replace(os.sep, '/')!r}",
        "--var", f"VIEW_BOX={a.box!r}",
        "--frames", str(frames), "--smoke",
    ]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        return r.returncode

    log_txt = (out_dir / "log.txt").read_text(encoding="utf-8", errors="replace")
    if "VIEWER_DONE" not in log_txt:
        print("ERROR: string viewer did not finish all items (see log.txt)", file=sys.stderr)
        return 1

    if a.sheet:
        shots = sorted(out_dir.glob("s*.png"))
        if shots:
            subprocess.run(
                [sys.executable, "-X", "utf8", str(SKILL / "scripts" / "sheet.py"),
                 *[str(p) for p in shots], "--out", str(out_dir / "sheet.png"), "--cols", "2", "--div", "1"],
                check=True,
            )
    print(f"viewer ok: {len(items)} strings rendered in {a.box} box -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
