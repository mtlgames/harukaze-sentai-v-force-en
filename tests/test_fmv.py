"""Movie subtitles in script/fmv: timed, in order, never two at once in one place, slow enough to read, and pack cleanly."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import fmv_subs
import font as font_mod

SILENT = {66}  # VF066 has music and no words


class TestFmvSubtitles(unittest.TestCase):
    def test_timing(self) -> None:
        ids = set()
        for path in sorted((ROOT / "script/fmv").glob("VF*.json")):
            entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
            ids.add(int(path.stem[2:]))
            for box in ("fmv_sub", "fmv_credit"):
                last = 0.0
                for e in (e for e in entries if e["box"] == box):
                    self.assertLessEqual(last, e["start"], e["id"])
                    self.assertLess(e["start"], e["end"], e["id"])
                    if box == "fmv_sub":
                        shown = re.sub(r"\{[^}]*\}", " ", e["en"])
                        self.assertLessEqual(len(shown) / (e["end"] - e["start"]), 22.5, f"{e['id']}: {shown}")
                    last = e["end"]
        want = set(range(1, 71)) - {36, *range(53, 61), *range(67, 70)} - SILENT
        self.assertEqual(ids, want)

    def test_pack_unpack_roundtrip_and_layout(self) -> None:
        movies = fmv_subs.compile_movies(ROOT / "script/fmv")
        blob, stats = fmv_subs.pack_table(ROOT / "script/fmv")
        unpacked = fmv_subs.unpack_table(blob)

        self.assertEqual(stats["movies"], 57)
        self.assertEqual(set(unpacked.keys()), set(movies.keys()))
        self.assertNotIn(66, unpacked)
        self.assertLess(len(blob), 0x10000, "SUBS table should stay compact inside free high RAM")

        total_cards = 0
        total_lines = 0
        for mid, cards in movies.items():
            # Verify non-overlapping frames within each box slot and valid VRAM geometry
            last_end = {"fmv_sub": 0, "fmv_credit": 0}
            for card in cards:
                self.assertGreaterEqual(card.start_frame, 1, card.entry_id)
                self.assertLess(card.start_frame, card.end_frame, card.entry_id)
                self.assertLess(card.end_frame, 0xFFFF, card.entry_id)
                self.assertLessEqual(last_end[card.box], card.start_frame, f"{card.entry_id} overlaps previous {card.box}")
                last_end[card.box] = card.end_frame
                for ln in card.lines:
                    self.assertEqual(ln.strip_x % 2, 0, card.entry_id)
                    self.assertEqual(ln.strip_w % 2, 0, card.entry_id)
                    self.assertGreaterEqual(ln.strip_x, 0, card.entry_id)
                    self.assertLessEqual(ln.strip_x + ln.strip_w, fmv_subs.FRAME_W, card.entry_id)
                    self.assertGreaterEqual(ln.strip_y, 0, card.entry_id)
                    self.assertLessEqual(ln.strip_y + fmv_subs.STRIP_H, fmv_subs.FRAME_H, card.entry_id)
                    self.assertLessEqual(ln.strip_w, fmv_subs.MAX_STRIP_W, card.entry_id)
                    self.assertGreaterEqual(ln.text_dx, 2, card.entry_id)
                    self.assertLessEqual(font_mod.vwf12_width(ln.text), 288, card.entry_id)

            dec = unpacked[mid]
            self.assertEqual(len(dec), len(cards))
            for orig, got in zip(cards, dec):
                sf, ef, dlines = got
                self.assertEqual((sf, ef), (orig.start_frame, orig.end_frame))
                self.assertEqual(
                    dlines,
                    [(l.strip_x, l.strip_y, l.strip_w, l.text_dx, l.text) for l in orig.lines],
                )
                total_lines += len(dlines)
            total_cards += len(dec)

        self.assertEqual(total_cards, stats["cards"])
        self.assertEqual(total_lines, stats["lines"])

        # Spot-check {clr} split on VF070_04 (2 cards: 2 lines then 1 line) and VF070_13 (2 credit cards)
        vf70_texts = ["|".join(l[4] for l in c[2]) for c in unpacked[70]]
        self.assertIn("What do we seek as we wander? There are|always, on some street corner,", vf70_texts)
        self.assertIn("lovers with a love song, promising a future.", vf70_texts)
        self.assertIn('Ending theme "SoNNaKiGaShiTe"|Lyrics: Noriko Miyagawa / Music: Takashi Furukawa|Arrangement: HF Factory|Vocals: Keiko Endo', vf70_texts)


if __name__ == "__main__":
    unittest.main()
