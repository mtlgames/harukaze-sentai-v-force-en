"""Unit tests for Phase 2 debug tools (save editor and string viewer parser)."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "debug"))
import save as save_mod  # noqa: E402
import viewer as viewer_mod  # noqa: E402


class TestSaveEditor(unittest.TestCase):
    def _base_mcd(self) -> bytes:
        if save_mod.DEFAULT_BASE.exists():
            return save_mod.DEFAULT_BASE.read_bytes()
        # Minimal synthetic valid PS1 .mcd with BISLPS-00578V-FORCE in block 1 for fresh-clone unit tests
        mcd = bytearray(save_mod.MCD_SIZE)
        mcd[0:2] = b"MC"
        mcd[0x80] = 0x51
        mcd[0x8A : 0x8A + len(save_mod.SAVE_NAME)] = save_mod.SAVE_NAME
        mcd[0x2000:0x2002] = b"SC"
        mcd[0x2000 + save_mod.SLOTS_OFF + save_mod.SLOT_STRIDE + save_mod.SLOT_STAGE_REL] = 2
        sv = save_mod.VForceSave(bytes(mcd))
        sv.fix_checksums()
        return bytes(sv.data)

    def test_base_save_checksums_valid(self):
        sv = save_mod.VForceSave(self._base_mcd())
        self.assertEqual(sv.verify_checksums(), [])
        self.assertEqual(sv.get_stage(1), 2)

    def test_edit_and_verify_roundtrip(self):
        sv = save_mod.VForceSave(self._base_mcd())
        sv.set_stage(1, 5)
        sv.set_pilot_levels(1, 99)
        sv.set_pilot_kills(1, 500)
        sv.set_flag(1, 0x64, True)
        sv.set_max_stage(16)
        sv.copy_slot(1, 9)
        sv.set_stage(9, 15)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "edited.mcd"
            sv.save(out)
            sv2 = save_mod.VForceSave.load(out)
            self.assertEqual(sv2.verify_checksums(), [])
            self.assertEqual(sv2.get_stage(1), 5)
            self.assertEqual(sv2.get_stage(9), 15)
            self.assertEqual(sv2.get_var(1, 0x44), 99)
            self.assertEqual(sv2.get_var(1, 0x52), 500)
            self.assertEqual(sv2.get_max_stage(), 16)

    def test_make_cases_all_valid(self):
        with tempfile.TemporaryDirectory() as td:
            base_p = Path(td) / "base.mcd"
            base_p.write_bytes(self._base_mcd())
            out_dir = Path(td) / "cases"
            save_mod.make_cases(base_p, out_dir)
            cases = sorted(out_dir.glob("case_*.mcd"))
            self.assertEqual(len(cases), 3)
            for p in cases:
                sv = save_mod.VForceSave.load(p)
                self.assertEqual(sv.verify_checksums(), [], msg=f"{p.name} invalid")


class TestStringViewer(unittest.TestCase):
    def test_iso_read_and_tak_parse(self):
        cue = ROOT / "build" / "vforce_en_disc1.cue"
        if not cue.exists():
            self.skipTest("build/vforce_en_disc1.cue not built")
        bpe = viewer_mod.read_iso_file_from_cue(cue, "TALK/TALK.BPE")
        self.assertGreater(len(bpe), 50000)  # its size follows the English text
        tak0 = viewer_mod.load_tak(0, cue, None, None)
        self.assertEqual(tak0[:4], b"TAK\x00")
        rows = viewer_mod.parse_tak_strings(tak0)
        self.assertGreater(len(rows), 40)


if __name__ == "__main__":
    unittest.main()
