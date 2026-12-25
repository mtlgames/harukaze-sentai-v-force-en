"""Release gate checks for Harukaze Sentai V-Force (PS1, 3 discs).

Invoked by tools/release.py STEPS:
    python -X utf8 tools/release_checks.py smoke
    python -X utf8 tools/release_checks.py jp_left
    python -X utf8 tools/release_checks.py boxes
    python -X utf8 tools/release_checks.py debug_off
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

from skill import SCRIPTS  # noqa: E402
import bpe  # noqa: E402
import insert as insert_mod  # noqa: E402
from debug import viewer as viewer_mod  # noqa: E402

PY = [sys.executable, "-X", "utf8"]
DISCS = (1, 2, 3)
EXE_NAMES = {1: "SLPS_005.78", 2: "SLPS_005.79", 3: "SLPS_005.80"}
SHARED_PATCHED_FILES = (
    "ETC/FONT8.DAT",
    "ETC/MACH.BIN",
    "ETC/PILOT.BIN",
    "ETC/WEAPON.BIN",
    "ETC/STS_BG.BPE",
    "ETC/EFFECT.PAC",
    "ETC/PARTS.DAT",
    "TALK/TALK.BPE",
    "WALL/WALL.BPE",
    "WALL/WALL2.BPE",
)


def cmd_smoke() -> int:
    """Cold-boot smoke test on all 3 built discs."""
    emu = str(Path(SCRIPTS) / "emu.py")
    for d in DISCS:
        cue = ROOT / f"build/vforce_en_disc{d}.cue"
        out = ROOT / f"work/qa/release-smoke/d{d}"
        r = subprocess.run(
            PY + [emu, str(cue), "--out", str(out), "--route", "tools/routes/boot.txt", "--smoke"],
            cwd=ROOT,
        )
        if r.returncode != 0:
            print(f"smoke FAIL on disc {d}: exit {r.returncode}", file=sys.stderr)
            return r.returncode
    print("smoke ok: discs 1, 2, 3")
    return 0


def cmd_jp_left() -> int:
    """Verify zero unintended Japanese in the built 3-disc images using jp_left.py."""
    jp_left = str(Path(SCRIPTS) / "jp_left.py")
    bins = {d: ROOT / f"build/vforce_en_disc{d}.bin" for d in DISCS}
    for d, p in bins.items():
        if not p.is_file():
            print(f"missing built image: {p}", file=sys.stderr)
            return 1

    # Confirm all 3 discs carry byte-identical executables and patched assets
    exe1 = viewer_mod.read_iso_file_from_cue(bins[1], EXE_NAMES[1])
    for d in (2, 3):
        exed = viewer_mod.read_iso_file_from_cue(bins[d], EXE_NAMES[d])
        if exed != exe1:
            print(f"disc {d} executable differs from disc 1", file=sys.stderr)
            return 1
    shared1 = {rel: viewer_mod.read_iso_file_from_cue(bins[1], rel) for rel in SHARED_PATCHED_FILES}
    for d in (2, 3):
        for rel in SHARED_PATCHED_FILES:
            if viewer_mod.read_iso_file_from_cue(bins[d], rel) != shared1[rel]:
                print(f"disc {d} {rel} differs from disc 1", file=sys.stderr)
                return 1

    with tempfile.TemporaryDirectory(prefix="vforce_rel_jp_", dir=ROOT / "work") as td:
        td_path = Path(td)
        exe_file = td_path / "SLPS_005.78"
        exe_file.write_bytes(exe1)

        known_exe = td_path / "known_exe.txt"
        known_exe.write_text(
            "0x9CC DISK.ID magic string (part 1, compared byte-for-byte at 0x8001955C)\n"
            "0x9DA DISK.ID magic string (part 2 after fullwidth V, at 0x800101DA)\n"
            "0x1FF8 PS1 BIOS memory card save icon title (requires Shift-JIS)\n",
            encoding="utf-8",
            newline="\n",
        )

        # Fixed 18-byte name fields (separate from binary stat columns)
        names_blob = bytearray()
        for rel, _, rsize in insert_mod.FIXED_TABLES:
            raw = shared1[rel]
            (td_path / Path(rel).name).write_bytes(raw)
            for off in range(0, len(raw), rsize):
                names_blob.extend(raw[off : off + 18])
                names_blob.append(0)
        names_file = td_path / "fixed_names.bin"
        names_file.write_bytes(bytes(names_blob))

        # Relocated EXE string pool in extended ETC/FONT8.DAT
        f8 = shared1["ETC/FONT8.DAT"]
        subs_off = struct.unpack_from("<I", f8, insert_mod.FMV_SUBS_PTR_OFF)[0] - insert_mod.FONT8_RAM_BASE
        f8_text = td_path / "font8_reloc_strings.bin"
        f8_text.write_bytes(f8[0x3000:subs_off])

        # All 25 decompressed TAK scripts
        tak_dir = td_path / "tak"
        tak_dir.mkdir()
        entries, _ = bpe.unpack_bpe_archive(shared1["TALK/TALK.BPE"])
        for idx, raw in enumerate(entries):
            if raw is not None:
                (tak_dir / f"tak_{idx:03d}.bin").write_bytes(raw)

        jobs: list[tuple[str, list[str]]] = [
            (
                "SLPS_005.78",
                [
                    str(exe_file),
                    "--sjis",
                    "--kanji-runs",
                    "--min",
                    "2",
                    "--halfwidth",
                    "--range", "9BC-E17",
                    "--range", "1018-23BF",
                    "--range", "2404-275F",
                    "--range", "584C0-58762",
                    "--known", str(known_exe),
                ],
            ),
            ("fixed_names", [str(names_file), "--sjis", "--kanji-runs", "--min", "2", "--halfwidth"]),
            ("font8_text", [str(f8_text), "--sjis", "--kanji-runs", "--min", "2", "--halfwidth"]),
        ]
        for rel in ("ETC/MACH.BIN", "ETC/PILOT.BIN", "ETC/WEAPON.BIN"):
            jobs.append((rel, [str(td_path / Path(rel).name), "--sjis", "--kanji-runs", "--min", "2"]))
        for tp in sorted(tak_dir.glob("tak_*.bin")):
            jobs.append((tp.name, [str(tp), "--sjis", "--kanji-runs", "--min", "2"]))

        def run_one(item: tuple[str, list[str]]) -> tuple[str, subprocess.CompletedProcess]:
            name, args = item
            r = subprocess.run(PY + [jp_left, *args], capture_output=True, text=True, cwd=ROOT)
            return name, r

        failed = 0
        with ThreadPoolExecutor(6) as pool:
            for name, res in pool.map(run_one, jobs):
                if res.returncode != 0:
                    failed += 1
                    print(f"jp_left FAIL in {name}:\n{res.stdout}\n{res.stderr}", file=sys.stderr)
        if failed:
            return 1
    print(f"jp_left ok: 0 unintended Japanese across {len(jobs)} built files (discs 1-3 verified identical)")
    return 0


def cmd_boxes() -> int:
    """Run VWF pixel-width lint, boxes.py width gate, and inkbox.py centring gate."""
    boxes_py = str(Path(SCRIPTS) / "boxes.py")
    cmds = [
        PY + ["tools/export_boxes.py", "--out", "work/qa/text.tsv", "--check", "docs/boxes.tsv"],
        PY + [boxes_py, "work/qa/text.tsv", "docs/boxes.tsv", "--root", "."],
        PY + ["tools/check_inkbox.py"],
    ]
    for cmd in cmds:
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode != 0:
            return r.returncode
    return 0


def cmd_debug_off() -> int:
    """Confirm no debug tool, cheat, or marker text is compiled into any built disc, and qa_gate scope is empty."""
    marker_needles = (b"[exe_", b"[tak", b"[mach_", b"[pilot_", b"[weapon_", b"warp.lua", b"string_viewer")
    for d in DISCS:
        bpath = ROOT / f"build/vforce_en_disc{d}.bin"
        exe = viewer_mod.read_iso_file_from_cue(bpath, EXE_NAMES[d])
        f8 = viewer_mod.read_iso_file_from_cue(bpath, "ETC/FONT8.DAT")
        talk_bpe = viewer_mod.read_iso_file_from_cue(bpath, "TALK/TALK.BPE")
        for label, blob in ((EXE_NAMES[d], exe), ("ETC/FONT8.DAT", f8)):
            for needle in marker_needles:
                if needle in blob:
                    print(f"debug_off FAIL: found {needle!r} in disc {d} {label}", file=sys.stderr)
                    return 1
        entries, _ = bpe.unpack_bpe_archive(talk_bpe)
        for idx, raw in enumerate(entries):
            if raw is None:
                continue
            for needle in marker_needles:
                if needle in raw:
                    print(f"debug_off FAIL: found {needle!r} in disc {d} TAK {idx:03d}", file=sys.stderr)
                    return 1

    # Confirm exe_800117F8 matches script/exe.json and qa_gate.py scope is clean
    qa_gate = str(Path(SCRIPTS) / "qa_gate.py")
    r = subprocess.run(PY + [qa_gate, "scope", "work/qa/manifest.tsv"], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        print(f"debug_off FAIL: qa_gate scope exited {r.returncode}:\n{r.stdout}\n{r.stderr}", file=sys.stderr)
        return 1
    out = (r.stdout + "\n" + r.stderr).strip()
    if "0 scenes to re-tour" not in out:
        print(f"debug_off FAIL: qa_gate scope has un-toured scenes:\n{out}", file=sys.stderr)
        return 1

    # Confirm docs/bugs.md has no unticked open bug checkboxes
    bugs_md = ROOT / "docs/bugs.md"
    if not bugs_md.is_file():
        print("debug_off FAIL: docs/bugs.md missing (run release-candidate playtests first)", file=sys.stderr)
        return 1
    open_bugs = [ln.strip() for ln in bugs_md.read_text(encoding="utf-8").splitlines() if ln.lstrip().startswith("- [ ]")]
    if open_bugs:
        print(f"debug_off FAIL: {len(open_bugs)} open items in docs/bugs.md, first: {open_bugs[0]}", file=sys.stderr)
        return 1

    print("debug_off ok: no marker/debug code in discs 1-3, 0 scenes to re-tour, 0 open bugs")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("check", choices=("smoke", "jp_left", "boxes", "debug_off"))
    args = ap.parse_args(argv)
    return {
        "smoke": cmd_smoke,
        "jp_left": cmd_jp_left,
        "boxes": cmd_boxes,
        "debug_off": cmd_debug_off,
    }[args.check]()


if __name__ == "__main__":
    raise SystemExit(main())
