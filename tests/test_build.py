import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import build
import check_rom


class Dump(unittest.TestCase):
    def listing(self, folder, sha1):
        dump = Path(folder, "dump.bin")
        dump.write_bytes(b"disc")
        pins = Path(folder, "rom.sha1")
        pins.write_text(f"# comment\n{sha1}  {dump.as_posix()}\n", encoding="utf-8")
        return pins

    def test_right_dump_passes_and_wrong_one_stops_the_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            check_rom.check(self.listing(tmp, hashlib.sha1(b"disc").hexdigest()))
            with self.assertRaises(SystemExit):
                check_rom.check(self.listing(tmp, "0" * 40))

    def test_every_disc_the_build_reads_is_pinned(self):
        pins = (ROOT / "rom.sha1").read_text(encoding="utf-8")
        for disc in build.DISCS:
            self.assertIn(build.source(disc).relative_to(ROOT).as_posix(), pins)


class Cue(unittest.TestCase):
    def test_cue_names_its_own_bin(self):
        for disc in build.DISCS:
            self.assertIn(f'"{build.target(disc).name}"', build.cue(disc))


if __name__ == "__main__":
    unittest.main()
