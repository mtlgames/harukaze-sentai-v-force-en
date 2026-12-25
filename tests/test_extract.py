"""Phase 4 extraction roundtrip and full range-coverage tests against the original unpacked disc."""
from __future__ import annotations

import json
from pathlib import Path
import re
import struct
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
import extract
import tak as tak_mod
import tbl as tbl_mod

JP_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uff61-\uff9f]")


class ExtractRoundtripAndCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = build.ensure_unpacked(1) / "tree"
        cls.table = tbl_mod.Table.load(ROOT / "tbl/jp.tbl")
        cls.exe = (cls.tree / "SLPS_005.78").read_bytes()
        cls.talk_entries, _ = bpe.unpack_bpe_archive((cls.tree / "TALK/TALK.BPE").read_bytes())
        cls.script_dir = ROOT / "script"

    def test_table_covers_all_font12_glyphs_and_control_codes(self):
        # Verify FONT12 3,489-glyph table is fully present in tbl/jp.tbl
        self.assertGreaterEqual(len(self.table.dec), 3489 + 63 + 80)
        # Control-code & fallback roundtrip samples (incl. #%c sprintf, fullwidth space, pause, wait)
        samples = [
            b"$C#F\xb8\xd8\xc3\xa8\xb6\xd9!",
            b"#%c\x88\xda\x93\xae#F@%s@\x90\xab\x94\\@#%c\xb5\xcc\xdf\xbc\xae\xdd#F@\x91\xd2\x8b@",
            b"$C\x83X\x81A,\x83X\x83e\x83\x89\x8f\xad\x8f\xab\x81I,@\x82\xae\x82\xcd\x82\xc1\x81I\x81I_",
            b"$C\x82b\x82c\x82\xf0\x82u\x83t\x83H\x81[\x83X\x82\xcc\x82c\x82h\x82r\x82b[ ]{%d}\x82\xc9@",
            b"\x81@\x81@\x20\x20",
        ]
        for raw in samples:
            text, used = self.table.decode(raw, 0, length=len(raw))
            self.assertEqual(used, len(raw))
            self.assertEqual(self.table.encode(text), raw)

    def test_exe_roundtrip_and_full_range_coverage(self):
        doc = json.loads((self.script_dir / "exe.json").read_text(encoding="utf-8"))
        entries = doc["entries"]
        self.assertGreater(len(entries), 250)

        covered = bytearray(len(self.exe))
        for a, b in extract.EXE_JUMP_TABLES:
            for o in range(extract.ram_to_off(a), extract.ram_to_off(b)):
                covered[o] = 1

        seen_addrs: set[int] = set()
        for e in entries:
            addr = int(e["addr"], 16)
            seen_addrs.add(addr)
            off = extract.ram_to_off(addr)
            raw = self.table.encode(e["jp"])
            self.assertEqual(len(raw), e["orig_len"], f"{e['id']} orig_len mismatch")
            self.assertEqual(self.exe[off : off + len(raw)], raw, f"{e['id']} byte mismatch")
            self.assertEqual(self.exe[off + len(raw)], 0, f"{e['id']} missing NUL terminator")

            # Verify every recorded pointer slot actually holds addr in the original EXE
            for slot_hex in e["refs"]["ptr"]:
                slot_off = extract.ram_to_off(int(slot_hex, 16))
                self.assertEqual(struct.unpack_from("<I", self.exe, slot_off)[0], addr, f"{e['id']} bad ptr slot {slot_hex}")

            # Verify no overlapping string spans
            for k in range(off, off + len(raw) + 1):
                self.assertEqual(covered[k], 0, f"{e['id']} overlaps another EXE span at 0x{extract.off_to_ram(k):08X}")
                covered[k] = 1

            # Only the verified DISK.ID magic string may hold Japanese with status == "data"
            if e["status"] == "data" and JP_RE.search(e["jp"]):
                self.assertEqual(e["id"], "exe_800101CC", f"unexpected Japanese in data entry {e['id']}: {e['jp']!r}")

        # Zero uncovered non-zero bytes inside .rdata text ranges
        for a, b in extract.EXE_RDATA_TEXT_RANGES:
            for o in range(extract.ram_to_off(a), extract.ram_to_off(b)):
                if not covered[o]:
                    self.assertEqual(
                        self.exe[o],
                        0,
                        f"uncovered non-zero byte 0x{self.exe[o]:02X} in EXE .rdata at 0x{extract.off_to_ram(o):08X}",
                    )

        # Every 32-bit pointer in .data/.sdata targeting .rdata/.sdata string regions must be in exe.json
        for r_start, r_end in ((0x80010000, 0x80012F40), (0x80053620, 0x80067F64)):
            for slot in range(r_start, r_end, 4):
                val = struct.unpack_from("<I", self.exe, extract.ram_to_off(slot))[0]
                if (0x80010000 <= val < 0x80011F60) or (0x80067C84 <= val < 0x80067F64):
                    if val == 0x80067D48 or extract._in_jump_table(val):
                        continue
                    self.assertIn(val, seen_addrs, f"pointer slot 0x{slot:08X} -> 0x{val:08X} missing from script/exe.json")

        # Zero unexplained 3+ kana Shift-JIS runs anywhere in SLPS_005.78 outside covered ranges
        i = extract.EXE_HDR
        n = len(self.exe)
        while i + 5 < n:
            if not covered[i]:
                j = i
                kana = 0
                while j + 1 < n and not covered[j] and not covered[j + 1]:
                    b1, b2 = self.exe[j], self.exe[j + 1]
                    if b1 in (0x82, 0x83) and 0x40 <= b2 <= 0xFC and b2 != 0x7F:
                        try:
                            ch = self.exe[j : j + 2].decode("cp932")
                        except UnicodeDecodeError:
                            break
                        if "\u3040" <= ch <= "\u30ff":
                            kana += 1
                            j += 2
                            continue
                    break
                self.assertLess(
                    kana,
                    3,
                    f"uncovered SJIS kana run in SLPS_005.78 at 0x{extract.off_to_ram(i):08X}: {self.exe[i:j]!r}",
                )
            i += 1

    def test_talk_roundtrip_relocation_and_full_coverage(self):
        total_strings = 0
        non_empty_scripts = 0
        for idx, raw_tak in enumerate(self.talk_entries):
            if raw_tak is None:
                continue
            non_empty_scripts += 1
            parsed = tak_mod.parse(raw_tak)
            # Byte-identical TAK bytecode rebuild
            self.assertEqual(tak_mod.rebuild(parsed), raw_tak, f"TAK {idx:03d} rebuild not byte-identical")

            # Relocating rebuild with lengthened strings must remain valid and preserve instruction count
            overrides: dict[int, bytes] = {}
            for ins in parsed.string_insns():
                assert ins.string_bytes is not None and ins.str_offset is not None
                if (ins.str_offset - ins.offset) + len(ins.string_bytes) + 6 <= tak_mod.TAK_MAX_INSN_LEN:
                    overrides[ins.offset] = ins.string_bytes + b"TEST!"
            relocated = tak_mod.rebuild(parsed, overrides)
            reparsed = tak_mod.parse(relocated)
            self.assertEqual(len(reparsed.string_insns()), len(parsed.string_insns()))

            # Check extracted script JSON matches every string instruction 1-for-1
            str_insns = parsed.string_insns()
            json_path = self.script_dir / "talk" / f"tak_{idx:03d}.json"
            if not str_insns:
                self.assertFalse(json_path.exists(), f"0-string TAK {idx:03d} should not have a script file")
            else:
                self.assertTrue(json_path.is_file(), f"missing {json_path}")
                doc = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertEqual(len(doc["entries"]), len(str_insns))
                for entry, ins in zip(doc["entries"], str_insns):
                    assert ins.string_bytes is not None and ins.str_offset is not None
                    self.assertEqual(entry["id"], f"tak{idx:03d}_{ins.offset:04X}")
                    self.assertEqual(int(entry["str_offset"], 16), ins.str_offset)
                    encoded = self.table.encode(entry["jp"])
                    self.assertEqual(encoded, ins.string_bytes, f"{entry['id']} encode(decode) mismatch")
                    self.assertNotIn("[", entry["jp"], f"unexpected hex escape in {entry['id']}: {entry['jp']!r}")
                total_strings += len(str_insns)

            # Verify zero hidden SJIS kana runs outside parsed string payloads in this TAK script
            str_mask = bytearray(len(raw_tak))
            for ins in str_insns:
                assert ins.str_offset is not None and ins.string_bytes is not None
                for k in range(ins.str_offset, ins.str_offset + len(ins.string_bytes) + 1):
                    str_mask[k] = 1
            i = tak_mod.TAK_HEADER_SIZE
            while i + 5 < len(raw_tak):
                if not str_mask[i]:
                    j = i
                    kana = 0
                    while j + 1 < len(raw_tak) and not str_mask[j] and not str_mask[j + 1]:
                        b1, b2 = raw_tak[j], raw_tak[j + 1]
                        if b1 in (0x82, 0x83) and 0x40 <= b2 <= 0xFC and b2 != 0x7F:
                            kana += 1
                            j += 2
                        else:
                            break
                    self.assertLess(kana, 3, f"uncovered SJIS kana in TAK {idx:03d}@0x{i:X}")
                i += 1

        self.assertEqual(non_empty_scripts, 25)
        self.assertEqual(total_strings, 1198)

    def test_fixed_tables_roundtrip_and_tail_clean(self):
        expected_counts = {"mach.json": 93, "pilot.json": 48, "weapon.json": 94}
        for rel, json_name, prefix, _box, rec_size in extract.FIXED_TABLES:
            raw = (self.tree / rel).read_bytes()
            doc = json.loads((self.script_dir / json_name).read_text(encoding="utf-8"))
            entries = doc["entries"]
            self.assertEqual(len(entries), expected_counts[json_name])
            self.assertEqual(len(raw), len(entries) * rec_size)
            for i, e in enumerate(entries):
                rec = raw[i * rec_size : (i + 1) * rec_size]
                field = rec[:18]
                nul = field.find(0)
                self.assertGreaterEqual(nul, 0)
                self.assertEqual(field[nul:], b"\x00" * (18 - nul))
                encoded = self.table.encode(e["jp"])
                self.assertEqual(encoded, field[:nul], f"{e['id']} roundtrip mismatch")
                self.assertNotIn("[", e["jp"], f"unexpected hex escape in {e['id']}")
                # Verify stat tail bytes [18:] hold no SJIS kana runs
                tail = rec[18:]
                for k in range(len(tail) - 1):
                    self.assertFalse(
                        tail[k] in (0x82, 0x83) and 0x40 <= tail[k + 1] <= 0xFC,
                        f"unexpected SJIS pair in {rel}[{i}] stat byte {18 + k}",
                    )

    def test_committed_script_matches_fresh_extraction_and_refuses_clobber(self):
        fresh = extract.extract_all(self.tree, self.table)
        committed_files = sorted(p.relative_to(self.script_dir) for p in self.script_dir.rglob("*.json")
                                 if p.parent.name != "fmv")  # movie subtitles: heard, not extracted
        self.assertEqual(committed_files, sorted(fresh.keys()))
        for rel, want_doc in fresh.items():
            have_doc = json.loads((self.script_dir / rel).read_text(encoding="utf-8"))
            self.assertEqual([e["id"] for e in have_doc["entries"]], [e["id"] for e in want_doc["entries"]], str(rel))
            for h, w in zip(have_doc["entries"], want_doc["entries"]):
                self.assertEqual(h["jp"], w["jp"], f"{rel} {w['id']} jp drift")

        # write_scripts without force must refuse to overwrite existing script files
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            extract.write_scripts(fresh, tmp, force=False)
            with self.assertRaises(FileExistsError):
                extract.write_scripts(fresh, tmp, force=False)

    def test_text_sources_identical_across_all_three_discs(self):
        for d in (2, 3):
            t = build.ensure_unpacked(d) / "tree"
            self.assertEqual((t / f"SLPS_005.{77 + d}").read_bytes(), self.exe, f"Disc {d} EXE differs")
            for rel in ("TALK/TALK.BPE", "ETC/MACH.BIN", "ETC/PILOT.BIN", "ETC/WEAPON.BIN"):
                self.assertEqual((t / rel).read_bytes(), (self.tree / rel).read_bytes(), f"Disc {d} {rel} differs")


if __name__ == "__main__":
    unittest.main()
