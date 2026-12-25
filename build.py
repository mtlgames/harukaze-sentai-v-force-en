"""Build the three discs: rom/*.bin -> build/vforce_en_disc<N>.bin + .cue. Refuses a dump that isn't in rom.sha1.

shortcut: copies the discs unmodified, replace the copy with the unpack/repack chain in phase 3."""
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.append(str(ROOT / "tools"))
import check_rom

DISCS = (1, 2, 3)


def source(disc):
    return ROOT / f"rom/Harukaze Sentai V-Force (Japan) (Disc {disc}).bin"


def target(disc):
    return ROOT / f"build/vforce_en_disc{disc}.bin"


def cue(disc):
    return f'FILE "{target(disc).name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'


def build(disc):
    out = target(disc)
    shutil.copyfile(source(disc), out)
    out.with_suffix(".cue").write_text(cue(disc), encoding="ascii")
    return out


if __name__ == "__main__":
    check_rom.check()
    (ROOT / "build").mkdir(exist_ok=True)
    with ThreadPoolExecutor() as pool:
        for path in pool.map(build, DISCS):
            print("built", path.relative_to(ROOT))
