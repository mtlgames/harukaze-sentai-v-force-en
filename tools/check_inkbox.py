"""Repeatable inkbox.py centring verification for Harukaze Sentai V-Force (PS1) Phase 8 QA.

Verifies all centred title, options, status-button, battle-badge, and FMV subtitle/credit boxes
on cold-boot English screenshots using $SKILL/scripts/inkbox.py.
"""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

from skill import SKILL as _SKILL  # noqa: E402

INKBOX = str(Path(_SKILL) / "scripts" / "inkbox.py")

CHECKS: list[tuple[str, str, str, list[str]]] = [
    ("title_screen Push START", "work/qa/cover/menus_title/title_screen/final.png", "80,188,160,24", ["--ink", "255,255,255", "--diff", "40", "--tol", "3"]),
    ("options_menu Options", "work/qa/cover/menus_title/options_menu/final.png", "124,100,72,26", ["--ink", "255,255,255", "--diff", "40", "--tol", "3"]),
    ("fmv_vf070_op top credit", "work/qa/cover/fmv_subs/fmv_vf070_op/fmv_op_0600.png", "0,12,320,34", ["--ink", "255,255,255", "--diff", "25", "--tol", "3"]),
    ("fmv_vf064_s1 bottom sub", "work/qa/cover/fmv_subs/fmv_vf064_s1/fmv_s1_1150.png", "0,192,320,40", ["--ink", "255,255,255", "--diff", "25", "--tol", "3"]),
    ("fmv_disc2_p2 bottom sub", "work/qa/cover/fmv_subs/fmv_disc2_p2/fmv_p2_0450.png", "0,192,320,40", ["--ink", "255,255,255", "--diff", "25", "--tol", "3"]),
    ("fmv_vf052_ed bottom sub", "work/qa/cover/fmv_subs/fmv_vf052_ed/fmv_ed_2200.png", "0,192,320,40", ["--ink", "255,255,255", "--diff", "25", "--tol", "3"]),
    ("combat_preview ATK badge", "work/qa/cover/menus_battle/map_combat_preview/final.png", "249,65,30,14", ["--ink", "248,184,0", "--diff", "80", "--tol", "3"]),
    ("status_overview Weapon btn", "work/qa/cover/graphics_sts/status_overview/final.png", "22,69,43,16", ["--ink", "255,255,255", "--diff", "40", "--tol", "2"]),
    ("status_overview Unit btn", "work/qa/cover/graphics_sts/status_overview/final.png", "2,88,29,16", ["--ink", "255,255,255", "--diff", "40", "--tol", "2"]),
    ("status_overview Pilot btn", "work/qa/cover/graphics_sts/status_overview/final.png", "57,88,29,16", ["--ink", "255,255,255", "--diff", "40", "--tol", "2"]),
    ("status_overview Option btn", "work/qa/cover/graphics_sts/status_overview/final.png", "23,107,41,16", ["--ink", "255,255,255", "--diff", "40", "--tol", "2"]),
]


def main() -> int:
    failed = 0
    for name, rel_img, rect, extra in CHECKS:
        img = ROOT / rel_img
        if not img.exists():
            print(f"FAIL {name}: missing {rel_img}")
            failed += 1
            continue
        r = subprocess.run([sys.executable, "-X", "utf8", INKBOX, str(img), rect, *extra], capture_output=True, text=True)
        status = "ok  " if r.returncode == 0 else "FAIL"
        print(f"{status} {name:28s}: {r.stdout.strip()} {r.stderr.strip()}".rstrip())
        if r.returncode != 0:
            failed += 1
    print(f"inkbox: {len(CHECKS) - failed}/{len(CHECKS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
