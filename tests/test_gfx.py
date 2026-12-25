"""The redrawn graphics keep the formats and buffers of the originals and change only what they mean to."""
from pathlib import Path
import struct
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import bpe  # noqa: E402
import build  # noqa: E402
import gfx  # noqa: E402


class Graphics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = build.ensure_unpacked(1) / "tree"
        cls.old = gfx.sources(cls.tree)
        cls.new, cls.pairs = gfx.build(cls.tree)

    def test_every_file_changes_and_none_grows(self):
        for path, data in self.new.items():
            self.assertNotEqual(data, self.old[path], path)
            self.assertLessEqual(len(data), len(self.old[path]), path)

    def test_untouched_screen_roundtrips_and_edited_ones_fit_the_loader(self):
        old = bpe.unpack_bpe_archive(self.old["ETC/STS_BG.BPE"])[0]
        new = bpe.unpack_bpe_archive(self.new["ETC/STS_BG.BPE"])[0]
        most = max(struct.unpack_from("<H", a, 6)[0] for a in old)  # one loader draws all six, so its buffer holds this many
        for n, (a, b) in enumerate(zip(old, new)):
            self.assertTrue((gfx.bg0_decode(gfx.bg0_encode(a, gfx.bg0_decode(a))) == gfx.bg0_decode(a)).all())
            self.assertLessEqual(struct.unpack_from("<H", b, 6)[0], most, f"screen {n}")
            self.assertEqual(struct.unpack_from("<H", b, 12)[0], len(b))
            self.assertEqual(a[0x10:0x30], b[0x10:0x30])

    def test_archives_keep_the_other_entries(self):
        for path, mine in (("WALL/WALL.BPE", {1, 6}), ("WALL/WALL2.BPE", {1}), ("ETC/EFFECT.PAC", {14, 15})):
            old, new = (bpe.unpack_archive(d[path])[0] for d in (self.old, self.new))
            self.assertEqual({n for n, (a, b) in enumerate(zip(old, new)) if a != b}, mine, path)

    def test_parts_outside_the_label_chunks_are_untouched(self):
        old, new = (np.frombuffer(d["ETC/PARTS.DAT"], np.uint8) for d in (self.old, self.new))
        free = np.ones(len(old), bool)
        for off, (w, h) in gfx.PARTS_SIZE.items():
            free[off:off + w * h // 2] = False
        self.assertTrue((old[free] == new[free]).all())


if __name__ == "__main__":
    unittest.main()
