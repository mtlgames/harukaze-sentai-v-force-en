"""Phase 3 identity build and archive/BPE roundtrip tests.

Always unpacks and repacks into a fresh temporary directory under work/ (never reads stale build/*.bin).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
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

BPE_ARCHIVES = (
    ("TALK/TALK.BPE", bpe.WORD_ALIGN, 25),
    ("ETC/FACE.BPE", bpe.WORD_ALIGN, 52),
    ("ETC/STS_BG.BPE", bpe.WORD_ALIGN, 6),
    ("ETC/UNIT.BPE", bpe.WORD_ALIGN, 55),
    ("ETC/WEAPON.BPE", bpe.WORD_ALIGN, 32),
    ("WALL/WALL.BPE", bpe.WORD_ALIGN, 7),
    ("WALL/WALL2.BPE", bpe.SECTOR_ALIGN, 30),
)
PAC_ARCHIVES = (
    ("ETC/EFFECT.PAC", bpe.WORD_ALIGN, 16),
)


def _sha1(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha1").hexdigest()


class IdentityBuildTests(unittest.TestCase):
    """Unpack all 3 original discs fresh, repack with no edits, and verify byte-identity + archive codecs."""

    @classmethod
    def setUpClass(cls):
        work_dir = ROOT / "work"
        work_dir.mkdir(exist_ok=True)
        cls._tmp = tempfile.TemporaryDirectory(prefix="identity_test_", dir=work_dir)
        cls.tmp = Path(cls._tmp.name)
        cls.unpack_root = cls.tmp / "unpack"
        cls.stage_root = cls.tmp / "stage"
        cls.out_dir = cls.tmp / "out"
        cls.pins = build._pinned_sha1s()

        with ThreadPoolExecutor(max_workers=len(build.DISCS)) as pool:
            cls.built = dict(
                zip(
                    build.DISCS,
                    pool.map(
                        lambda d: build.build(
                            d,
                            out_dir=cls.out_dir,
                            unpack_root=cls.unpack_root,
                            stage_root=cls.stage_root,
                            fresh=True,
                            identity=True,
                        ),
                        build.DISCS,
                    ),
                )
            )

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_all_three_discs_repack_byte_identical(self):
        for d in build.DISCS:
            orig = build.source(d)
            rebuilt = self.built[d]
            rel_orig = orig.relative_to(ROOT).as_posix()
            want_sha1 = self.pins[rel_orig]

            self.assertEqual(rebuilt.stat().st_size, orig.stat().st_size, f"Disc {d} size mismatch")
            self.assertEqual(_sha1(rebuilt), want_sha1, f"Disc {d} SHA-1 mismatch (not byte-identical)")
            cue_text = rebuilt.with_suffix(".cue").read_text(encoding="ascii")
            self.assertIn(f'"{rebuilt.name}"', cue_text)

    def test_staged_patch_reaches_rebuilt_disc_without_mutating_unpack(self):
        """Proves layout.xml uses relative paths and write_staged_file breaks hardlinks."""
        marker = b"VFORCE_STAGED_MARKER_TEST_01\n"
        orig_disk_id = (self.unpack_root / "disc1" / "tree" / "DISK.ID").read_bytes()
        self.assertEqual(len(marker), len(orig_disk_id))

        patched_out = self.tmp / "patched_out"
        patched_bin = build.build(
            1,
            out_dir=patched_out,
            unpack_root=self.unpack_root,
            stage_root=self.tmp / "patched_stage",
            fresh=False,
            identity=False,
            patch_fn=lambda stage_dir, _d, _lang: disc_io.write_staged_file(stage_dir, "DISK.ID", marker),
        )
        # Pristine unpack must remain untouched
        self.assertEqual((self.unpack_root / "disc1" / "tree" / "DISK.ID").read_bytes(), orig_disk_id)
        # Marker must be present in the rebuilt disc image (near the start, in root directory files)
        with open(patched_bin, "rb") as f:
            head = f.read(1 << 20)  # DISK.ID is in the first 1 MB of the disc
        self.assertIn(marker, head, "Patched marker missing from rebuilt .bin — layout.xml path bug?")

    def test_all_archive_containers_repack_byte_identical(self):
        tree = self.unpack_root / "disc1" / "tree"
        for rel, want_align, want_nonempty in BPE_ARCHIVES + PAC_ARCHIVES:
            with self.subTest(archive=rel):
                raw = (tree / rel).read_bytes()
                entries, align = bpe.unpack_archive(raw)
                self.assertEqual(align, want_align)
                self.assertEqual(sum(e is not None for e in entries), want_nonempty)
                repacked = bpe.pack_archive(entries, align=align)
                self.assertEqual(repacked, raw, f"{rel} container repack not byte-identical")

    def test_all_207_bpe_entries_decompress_and_roundtrip(self):
        tree = self.unpack_root / "disc1" / "tree"
        total_entries = 0
        for rel, want_align, want_nonempty in BPE_ARCHIVES:
            with self.subTest(archive=rel):
                raw = (tree / rel).read_bytes()
                raw_entries, align = bpe.unpack_archive(raw)
                self.assertEqual(align, want_align)
                dec_entries = [bpe.decompress(e) if e is not None else None for e in raw_entries]
                nonempty_idxs = [i for i, e in enumerate(dec_entries) if e is not None]
                self.assertEqual(len(nonempty_idxs), want_nonempty)
                total_entries += len(nonempty_idxs)

                # Full recompress roundtrip for every archive we will modify + representative entries of all others
                if rel in ("TALK/TALK.BPE", "ETC/STS_BG.BPE", "WALL/WALL.BPE"):
                    check_idxs = nonempty_idxs
                else:
                    check_idxs = [nonempty_idxs[0], nonempty_idxs[-1]]

                recompressed: list[bytes | None] = list(raw_entries)
                for idx in check_idxs:
                    dec = dec_entries[idx]
                    assert dec is not None
                    recmp = bpe.compress(dec)
                    self.assertEqual(bpe.decompress(recmp), dec, f"{rel}[{idx}] BPE roundtrip mismatch")
                    recompressed[idx] = recmp

                rebuilt = bpe.pack_archive(recompressed, align=align)
                if rel in bpe.ARCHIVE_LIMITS:
                    self.assertLessEqual(
                        len(rebuilt),
                        bpe.ARCHIVE_LIMITS[rel],
                        f"{rel} recompressed size {len(rebuilt)} exceeds load cap {bpe.ARCHIVE_LIMITS[rel]}",
                    )

        self.assertEqual(total_entries, 207)

    def test_patch_bpe_archive_preserves_untouched_and_enforces_limit(self):
        tree = self.unpack_root / "disc1" / "tree"
        orig = (tree / "ETC/STS_BG.BPE").read_bytes()
        orig_raw, _ = bpe.unpack_archive(orig)
        dec0 = bpe.decompress(orig_raw[0])
        patched = bpe.patch_bpe_archive(orig, {0: dec0}, limit=bpe.ARCHIVE_LIMITS["ETC/STS_BG.BPE"])
        patched_raw, _ = bpe.unpack_archive(patched)
        # Untouched entries 1..5 must be byte-identical to original compressed chunks
        self.assertEqual(patched_raw[1:], orig_raw[1:])
        self.assertEqual(bpe.decompress(patched_raw[0]), dec0)
        # Exceeding limit must raise ValueError
        with self.assertRaises(ValueError):
            bpe.patch_bpe_archive(orig, {0: dec0}, limit=100)

    def test_bpe_rejects_bad_checksum_and_bad_magic(self):
        sample = bpe.compress(b"Harukaze Sentai V-Force " * 40)
        self.assertEqual(bpe.decompress(sample), b"Harukaze Sentai V-Force " * 40)
        bad_csum = bytearray(sample)
        bad_csum[22] ^= 0xFF
        with self.assertRaises(ValueError):
            bpe.decompress(bytes(bad_csum))
        bad_magic = b"NOPE1234" + sample[8:]
        with self.assertRaises(ValueError):
            bpe.decompress(bad_magic)


if __name__ == "__main__":
    unittest.main()
