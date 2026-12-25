"""Movie subtitles in script/fmv: timed, in order, never two at once in one place, and slow enough to read."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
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


if __name__ == "__main__":
    unittest.main()
