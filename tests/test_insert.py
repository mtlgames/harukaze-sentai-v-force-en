"""Phase 7 full English insert verification: romdiff allowed ranges, table completeness, caps, graphics, FMV table, jp_left, polish."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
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
import fmv_subs
import insert as insert_mod
import romdiff


def _asm_allowed_ranges(exe_len: int) -> list[tuple[int, int]]:
    """Derive exact allowed EXE byte ranges from asm/vforce_en.asm by assembling onto all-00 and all-FF images."""
    z0 = bytearray(exe_len)
    z1 = bytearray(b"\xff" * exe_len)
    f8 = bytearray(0x3000)
    insert_mod._assemble_asm(z0, bytearray(f8), bytes(z0), [])
    insert_mod._assemble_asm(z1, bytearray(f8), bytes(z1), [])
    ranges: list[tuple[int, int]] = []
    i = 0
    while i < exe_len:
        if z0[i] != 0x00 or z1[i] != 0xFF:
            j = i
            while j < exe_len and (z0[j] != 0x00 or z1[j] != 0xFF):
                j += 1
            ranges.append((i, j))
            i = j
        else:
            i += 1
    return ranges


def _exe_text_allowed_ranges() -> list[tuple[int, int]]:
    """Every byte in SLPS_005.78 owned by a translatable string slot, pointer slot, or lui/addiu pair."""
    doc = json.loads((ROOT / "script" / "exe.json").read_text(encoding="utf-8"))
    ranges: list[tuple[int, int]] = []
    for e in doc["entries"]:
        if e.get("status") == "data" or not e.get("en"):
            continue
        off = insert_mod.ram_to_off(int(e["addr"], 16))
        ranges.append((off, off + int(e["slot_cap"])))
        for phex in e["refs"]["ptr"]:
            poff = insert_mod.ram_to_off(int(phex, 16))
            ranges.append((poff, poff + 4))
        for lref in e["refs"]["lui"]:
            for key in ("lui", "use"):
                loff = insert_mod.ram_to_off(int(lref[key], 16))
                ranges.append((loff, loff + 4))
    return ranges


class TestPhase7Insert(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.unpack1 = build.ensure_unpacked(1)
        cls.orig_tree = cls.unpack1 / "tree"
        cls.td = tempfile.TemporaryDirectory(prefix="vforce_p7_", dir=ROOT / "work")
        cls.stage = Path(cls.td.name) / "stage"
        cls.writes_path = Path(cls.td.name) / "writes.txt"
        cls.slots_path = Path(cls.td.name) / "slots.txt"
        disc_io.stage_tree(cls.unpack1, cls.stage)
        cls.stats = insert_mod.patch_tree(
            cls.stage,
            1,
            "en",
            marker=False,
            writes_out=cls.writes_path,
            slots_out=cls.slots_path,
        )
        cls.new_tree = cls.stage / "tree"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.td.cleanup()

    def test_table_counts_match_all_translated_entries(self) -> None:
        exe_en = sum(1 for e in json.loads((ROOT / "script/exe.json").read_text(encoding="utf-8"))["entries"]
                     if e.get("status") != "data" and e.get("en"))
        fixed_en = sum(
            1
            for _, jname, _ in insert_mod.FIXED_TABLES
            for e in json.loads((ROOT / "script" / jname).read_text(encoding="utf-8"))["entries"]
            if e.get("status") != "data" and e.get("en")
        )
        tak_en = sum(
            1
            for p in (ROOT / "script/talk").glob("tak_*.json")
            for e in json.loads(p.read_text(encoding="utf-8"))["entries"]
            if e.get("status") != "data" and e.get("en")
        )
        self.assertEqual(self.stats["exe_written"], exe_en)
        self.assertEqual(self.stats["fixed_written"], fixed_en)
        self.assertEqual(self.stats["tak_written"], tak_en)
        self.assertEqual(self.stats["fmv_movies"], 57)
        self.assertEqual(self.stats["fmv_cards"], 873)

    def test_exe_romdiff_allowed_ranges_and_writes(self) -> None:
        orig_exe = (self.orig_tree / "SLPS_005.78").read_bytes()
        new_exe = (self.new_tree / "SLPS_005.78").read_bytes()
        self.assertEqual(len(orig_exe), len(new_exe))

        allowed = [range(a, b) for a, b in _asm_allowed_ranges(len(orig_exe)) + _exe_text_allowed_ranges()]
        writes = []
        for line in self.writes_path.read_text(encoding="utf-8").splitlines():
            off_h, exp_h, got_h, by = line.split(None, 3)
            writes.append((int(off_h, 16), bytes.fromhex(exp_h), bytes.fromhex(got_h), by))
        errs, ok_bytes = romdiff.check(orig_exe, new_exe, allowed, writes)
        self.assertEqual(errs, [], f"EXE writes outside allowed ranges or write log:\n" + "\n".join(errs[:20]))
        self.assertGreater(ok_bytes, 0)

    def test_font8_fmv_subs_and_archive_caps(self) -> None:
        f8 = (self.new_tree / "ETC/FONT8.DAT").read_bytes()
        self.assertEqual(len(f8) % 0x800, 0)
        self.assertLessEqual(insert_mod.FONT8_RAM_BASE + len(f8), insert_mod.RELOC_STR_LIMIT)

        subs_ptr = struct.unpack_from("<I", f8, insert_mod.FMV_SUBS_PTR_OFF)[0]
        self.assertGreaterEqual(subs_ptr, insert_mod.RELOC_STR_BASE)
        subs_off = subs_ptr - insert_mod.FONT8_RAM_BASE
        self.assertEqual(f8[subs_off : subs_off + 4], fmv_subs.MAGIC)
        unpacked = fmv_subs.unpack_table(f8[subs_off:])
        self.assertEqual(len(unpacked), 57)

        talk_bpe = (self.new_tree / "TALK/TALK.BPE").read_bytes()
        self.assertLessEqual(len(talk_bpe), insert_mod.TALK_BPE_EXPANDED_LIMIT)
        entries, _ = bpe.unpack_bpe_archive(talk_bpe)
        for idx, raw in enumerate(entries):
            if raw is not None:
                self.assertLessEqual(len(raw), 0x4000, f"decompressed TAK {idx:03d} exceeds 0x4000 slot")

        # All 5 redrawn graphics archives/files landed in the staged tree and stay within original sizes
        for rel in ("ETC/STS_BG.BPE", "ETC/EFFECT.PAC", "ETC/PARTS.DAT", "WALL/WALL.BPE", "WALL/WALL2.BPE"):
            old_b = (self.orig_tree / rel).read_bytes()
            new_b = (self.new_tree / rel).read_bytes()
            self.assertNotEqual(new_b, old_b, f"{rel} was not patched in English build")
            self.assertLessEqual(len(new_b), len(old_b), f"{rel} grew past original buffer size")

    def test_jp_left_on_english_build(self) -> None:
        """Zero unintended Japanese left in EXE text ranges, relocated pool, fixed tables, or decompressed TAK scripts."""
        with tempfile.TemporaryDirectory(prefix="vforce_jp_", dir=ROOT / "work") as td:
            td_path = Path(td)
            tak_dir = td_path / "tak"
            tak_dir.mkdir()
            entries, _ = bpe.unpack_bpe_archive((self.new_tree / "TALK/TALK.BPE").read_bytes())
            for idx, raw in enumerate(entries):
                if raw is not None:
                    (tak_dir / f"tak_{idx:03d}.bin").write_bytes(raw)

            # Known intentional Shift-JIS runs inside SLPS_005.78 text ranges:
            # 0x9CC / 0x9DA (0x800101CC): DISK.ID magic signature compared byte-for-byte at 0x8001955C
            # 0x1FF8 (0x800117F8): PS1 BIOS Memory Card icon title (must be fullwidth Shift-JIS)
            known_exe = td_path / "known_exe.txt"
            known_exe.write_text(
                "0x9CC DISK.ID magic string (part 1, compared byte-for-byte at 0x8001955C)\n"
                "0x9DA DISK.ID magic string (part 2 after fullwidth V, at 0x800101DA)\n"
                "0x1FF8 PS1 BIOS memory card save icon title (requires Shift-JIS)\n",
                encoding="utf-8",
                newline="\n",
            )

            # Verify exe_800117F8 matches script/exe.json and is fullwidth Shift-JIS <= 24 B
            exe_entries = {e["id"]: e for e in json.loads((ROOT / "script/exe.json").read_text(encoding="utf-8"))["entries"]}
            new_exe = (self.new_tree / "SLPS_005.78").read_bytes()
            save_raw = new_exe[0x1FF8 : new_exe.index(0, 0x1FF8)]
            self.assertLessEqual(len(save_raw), 24)
            self.assertEqual(save_raw.decode("cp932"), exe_entries["exe_800117F8"]["en"])

            # Extract fixed 18-byte name fields alone so --halfwidth doesn't hit binary stat bytes
            names_blob = bytearray()
            for rel, _, rsize in insert_mod.FIXED_TABLES:
                raw = (self.new_tree / rel).read_bytes()
                for off in range(0, len(raw), rsize):
                    names_blob.extend(raw[off : off + 18])
                    names_blob.append(0)
            names_file = td_path / "fixed_names.bin"
            names_file.write_bytes(bytes(names_blob))

            # Relocated EXE string pool inside ETC/FONT8.DAT (0x3000..subs_off); FMV SUBS table text is ASCII-checked separately
            f8_bytes = (self.new_tree / "ETC/FONT8.DAT").read_bytes()
            subs_off = struct.unpack_from("<I", f8_bytes, insert_mod.FMV_SUBS_PTR_OFF)[0] - insert_mod.FONT8_RAM_BASE
            f8_text = td_path / "font8_reloc_strings.bin"
            f8_text.write_bytes(f8_bytes[0x3000:subs_off])

            jobs: list[tuple[str, list[str]]] = [
                (
                    "SLPS_005.78",
                    [
                        str(self.new_tree / "SLPS_005.78"),
                        "--sjis",
                        "--kanji-runs",
                        "--min",
                        "2",
                        "--halfwidth",
                        # .rdata text excluding the two 32-bit code jump tables (0xE18-0x1017 and 0x23C0-0x2403) + .sdata text
                        "--range",
                        "9BC-E17",
                        "--range",
                        "1018-23BF",
                        "--range",
                        "2404-275F",
                        "--range",
                        "584C0-58762",
                        "--known",
                        str(known_exe),
                    ],
                ),
                ("fixed_names", [str(names_file), "--sjis", "--kanji-runs", "--min", "2", "--halfwidth"]),
                ("font8_text", [str(f8_text), "--sjis", "--kanji-runs", "--min", "2", "--halfwidth"]),
            ]
            for rel in ("ETC/MACH.BIN", "ETC/PILOT.BIN", "ETC/WEAPON.BIN"):
                jobs.append((rel, [str(self.new_tree / rel), "--sjis", "--kanji-runs", "--min", "2"]))
            for tp in sorted(tak_dir.glob("tak_*.bin")):
                jobs.append((tp.name, [str(tp), "--sjis", "--kanji-runs", "--min", "2"]))

            def run_jp(item: tuple[str, list[str]]) -> tuple[str, subprocess.CompletedProcess]:
                name, args = item
                r = subprocess.run(
                    [sys.executable, "-X", "utf8", str(ROOT / "tools/run_skill.py"), "jp_left.py", *args],
                    capture_output=True,
                    text=True,
                    cwd=ROOT,
                )
                return name, r

            with ThreadPoolExecutor(6) as pool:
                for name, res in pool.map(run_jp, jobs):
                    self.assertEqual(res.returncode, 0, f"leftover JP in English {name}:\n{res.stdout}\n{res.stderr}")

    def test_story_gate_and_polish_fully_ticked(self) -> None:
        r = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(ROOT / "tools/run_skill.py"),
                "qa_gate.py",
                "check",
                "work/qa/story/manifest.tsv",
                "work/qa/story/verdicts",
                "--polish",
                "docs/polish.md",
            ],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        self.assertEqual(r.returncode, 0, f"story/polish gate failed:\n{r.stdout}\n{r.stderr}")


if __name__ == "__main__":
    unittest.main()
