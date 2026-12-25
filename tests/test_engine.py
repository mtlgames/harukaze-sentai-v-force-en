"""Phase 5 engine tests: VWF font tables, MIPS hook assembly & branch-target safety, marker insert, romdiff, jp_left, width gate."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import bpe
import build
import disc as disc_io
import export_boxes
import font as font_mod
import insert as insert_mod
import tbl as tbl_mod


class TestPhase5Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.unpack1 = build.ensure_unpacked(1)
        cls.orig_exe = (cls.unpack1 / "tree" / "SLPS_005.78").read_bytes()

    def test_vwf_fonts_and_widths_tsv(self) -> None:
        w12, b12, map12 = font_mod.build_vwf12_tables()
        w8, b8, map8 = font_mod.build_vwf8_tables()
        self.assertEqual(len(w12), 256)
        self.assertEqual(len(b12), 128 * 16)
        self.assertEqual(len(w8), 256)
        self.assertEqual(len(b8), 128 * 8)
        self.assertEqual(len(map12), 95, "vwf12 must cover all 95 printable ASCII glyphs 0x20..0x7E")
        # All digits '0'..'9' in vwf12 must be uniform tabular 6px
        self.assertEqual({map12[str(d)] for d in range(10)}, {6})
        # Digits '0'..'9' in vwf8 must be 0 so native 8x8 stat tables stay pixel-identical
        for d in "0123456789/~()*+- ":
            self.assertEqual(w8[ord(d)], 0)
        # Committed widths TSV matches generator
        tsv = (ROOT / "tbl" / "vwf12_widths.tsv").read_text(encoding="utf-8")
        want = "\n".join(f"{ch}\t{w}" for ch, w in sorted(map12.items(), key=lambda kv: ord(kv[0]))) + "\n"
        self.assertEqual(tsv, want)

    def test_en_table_encodes_all_ascii_and_controls(self) -> None:
        t = tbl_mod.Table.load(ROOT / "tbl" / "en.tbl")
        # Comma is 1-byte literal 0x2C; {pause} is remapped to 0x7C
        self.assertEqual(t.encode(","), b",")
        self.assertEqual(t.encode("{pause}"), b"|")
        # Control chars escape via '&<byte>', while #%c stays raw printf color prefix
        self.assertEqual(t.encode("[id]"), b"&[id&]")
        self.assertEqual(t.encode("#%cMove{cF}"), b"#%cMove#F")
        self.assertEqual(t.encode("Unit #1"), b"Unit &#1")
        # All 95 printable ASCII characters encode cleanly
        all95 = "".join(chr(c) for c in range(0x20, 0x7F))
        enc = t.encode(all95)
        self.assertNotIn(0, enc)

    def test_asm_hooks_branch_target_safety(self) -> None:
        """Assemble asm/vforce_en.asm with -erroronwarning and verify no branch/jump lands strictly inside any hook span."""
        exe_buf = bytearray(self.orig_exe)
        f8_buf = bytearray(0x3000)
        log: list[str] = []
        insert_mod._assemble_asm(exe_buf, f8_buf, self.orig_exe, log)

        # Find contiguous modified instruction spans inside .text (0x80012F40..0x80053620)
        code_spans: list[tuple[int, int]] = []
        i = insert_mod.ram_to_off(0x80012F40)
        end = insert_mod.ram_to_off(0x80053620)
        while i < end:
            if exe_buf[i : i + 4] != self.orig_exe[i : i + 4]:
                j = i
                while j < end and exe_buf[j : j + 4] != self.orig_exe[j : j + 4]:
                    j += 4
                ra = i - insert_mod.EXE_HDR + insert_mod.EXE_BASE
                rb = j - insert_mod.EXE_HDR + insert_mod.EXE_BASE
                code_spans.append((ra, rb))
                i = j
            else:
                i += 4
        self.assertTrue(code_spans, "expected at least one code hook span")

        # Scan all MIPS branches and jumps in .text for targets strictly inside (lo, hi)
        bad: list[str] = []
        c_start = insert_mod.ram_to_off(0x80012F40)
        for off in range(c_start, end, 4):
            pc = off - insert_mod.EXE_HDR + insert_mod.EXE_BASE
            ins = struct.unpack_from("<I", self.orig_exe, off)[0]
            op = (ins >> 26) & 0x3F
            tgt = None
            if op in (2, 3):  # j / jal
                tgt = (pc & 0xF0000000) | ((ins & 0x03FFFFFF) << 2)
            elif op in (1, 4, 5, 6, 7):  # branches
                imm = ins & 0xFFFF
                simm = imm - 0x10000 if imm >= 0x8000 else imm
                tgt = (pc + 4 + (simm << 2)) & 0xFFFFFFFF
            if tgt is not None:
                for lo, hi in code_spans:
                    if lo < tgt < hi:
                        bad.append(f"0x{pc:08X} -> 0x{tgt:08X} strictly inside hook 0x{lo:08X}..0x{hi:08X}")
        self.assertEqual(bad, [], f"branches land strictly inside hook spans: {bad}")

    def test_marker_insert_romdiff_and_jp_left(self) -> None:
        """Patch a temp staged Disc 1 tree in marker mode; verify romdiff, caps, and zero missed JP text."""
        with tempfile.TemporaryDirectory(prefix="vforce_p5_", dir=ROOT / "work") as td:
            stage = Path(td) / "stage"
            disc_io.stage_tree(self.unpack1, stage)
            stats = insert_mod.patch_tree(stage, 1, "en", marker=True)
            self.assertEqual(stats["exe_written"], 294)
            self.assertEqual(stats["fixed_written"], 223)
            self.assertEqual(stats["tak_written"], 1198)
            self.assertLessEqual(stats["talk_bpe_size"], insert_mod.TALK_BPE_EXPANDED_LIMIT)
            self.assertEqual(stats["font8_size"] % 0x800, 0)

            # Decompress all 25 TALK.BPE entries and run jp_left.py on fixed tables + TAKs
            tak_dir = Path(td) / "tak_dec"
            tak_dir.mkdir()
            entries, _ = bpe.unpack_bpe_archive((stage / "tree" / "TALK" / "TALK.BPE").read_bytes())
            for idx, raw in enumerate(entries):
                if raw is not None:
                    (tak_dir / f"tak_{idx:03d}.bin").write_bytes(raw)

            targets = [
                stage / "tree" / "ETC" / "MACH.BIN",
                stage / "tree" / "ETC" / "PILOT.BIN",
                stage / "tree" / "ETC" / "WEAPON.BIN",
                *sorted(tak_dir.glob("tak_*.bin")),
            ]

            def jp_left(target: Path) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [sys.executable, "-X", "utf8", str(ROOT / "tools" / "run_skill.py"), "jp_left.py", str(target), "--sjis", "--kanji-runs", "--min", "2"],
                    capture_output=True,
                    text=True,
                    cwd=ROOT,
                )

            with ThreadPoolExecutor(6) as pool:
                results = list(pool.map(jp_left, targets))
            for target, r in zip(targets, results):
                self.assertEqual(r.returncode, 0, f"leftover JP in marker {target.name}:\n{r.stdout}")

    def test_width_gate_boxes_py(self) -> None:
        """Export TEXT.tsv and verify boxes.py + pixel-width check exit 0."""
        with tempfile.TemporaryDirectory(prefix="vforce_box_", dir=ROOT / "work") as td:
            text_tsv = Path(td) / "text.tsv"
            count = export_boxes.export_text_tsv(ROOT / "script", text_tsv, lang="en")
            self.assertEqual(count, 1715)
            r = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(ROOT / "tools" / "run_skill.py"),
                    "boxes.py",
                    str(text_tsv),
                    str(ROOT / "docs" / "boxes.tsv"),
                    "--root",
                    str(ROOT),
                ],
                capture_output=True,
                text=True,
                cwd=ROOT,
            )
            self.assertEqual(r.returncode, 0, f"boxes.py failed:\n{r.stdout}\n{r.stderr}")
            self.assertEqual(export_boxes.check_px_budgets(text_tsv, ROOT / "docs" / "boxes.tsv"), [])


if __name__ == "__main__":
    unittest.main()
