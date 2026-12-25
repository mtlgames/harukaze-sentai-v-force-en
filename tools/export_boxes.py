"""Export all non-data script entries to TEXT.tsv for boxes.py and validate VWF pixel budgets.

Usage:
    python -X utf8 tools/export_boxes.py --out work/qa/text.tsv
    python -X utf8 tools/export_boxes.py --out work/qa/text.tsv --check docs/boxes.tsv
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

import font as font_mod

CTRL_RE = re.compile(r"\{[^}]+\}|#%c")

# Fine-grained box group overrides for EXE entries that share a broad extractor tag but render in distinct windows.
# Every group here corresponds 1-to-1 with a measured row in docs/boxes.tsv.
EXE_GROUP_MAP: dict[str, str] = {
    # Unit Action Menu (widened 40 -> 64 px at 0x8002F89C)
    "exe_80011C88": "exe_action_menu",
    "exe_80011C94": "exe_action_menu",
    "exe_80067F10": "exe_action_menu",
    # Map System Menu (widened 24 -> 72 px at 0x8002FD7C)
    "exe_80011ECC": "exe_sysmenu",
    # Top-right Terrain Effect box (80 px)
    "exe_80011CCC": "exe_terrain_box",
    "exe_80011CD8": "exe_terrain_box",
    "exe_80011CE8": "exe_terrain_box",
    # Map Config menu list (96 px at 0x8002FC0C)
    "exe_80011EA0": "exe_config_list",
    # Battle / Intermission / Suspend confirmation prompts (192 px at 0x8002E61C / 0x8002E6E4)
    "exe_80011C04": "exe_battle_prompt",
    "exe_80011C2C": "exe_battle_prompt",
    "exe_80011C50": "exe_battle_prompt",
    "exe_80011C74": "exe_battle_prompt",
    "exe_80011CF8": "exe_battle_prompt",
    "exe_80011D20": "exe_battle_prompt",
    "exe_80011D2C": "exe_battle_prompt",
    "exe_80011D54": "exe_battle_prompt",
    "exe_80011D84": "exe_battle_prompt",
    # Title screen & Options sub-boxes
    "exe_80010A50": "exe_push_start",     # 64 px at 0x80027B88
    "exe_800109AC": "exe_options_box",    # 64 px tiny Options header box
    "exe_80010A68": "exe_page_counter",   # 64 px at 0x80028288
    "exe_80011B0C": "exe_page_counter",   # 64 px at 0x8002D2A0
    "exe_800109D8": "exe_options_hdr",    # 208 px Options submenu choice list
    "exe_80010A78": "exe_options_hdr",    # 208 px at 0x80028A7C
    "exe_80010A90": "exe_options_hdr",
    "exe_80010AA8": "exe_options_hdr",
    "exe_80010AC4": "exe_options_hdr",
    "exe_800108B4": "exe_title_prompt",   # 208 px at 0x80027A00
    "exe_80010904": "exe_title_prompt",
    "exe_80010910": "exe_title_prompt",
    "exe_80010938": "exe_title_prompt",
    "exe_8001095C": "exe_title_prompt",
    "exe_80010978": "exe_title_prompt",
    "exe_80010990": "exe_title_prompt",
    "exe_800109B8": "exe_title_prompt",
    # Equip UI sub-boxes
    "exe_80010880": "exe_equip_status",   # 64 px right-aligned Move/Atk/Equip stat slots
    "exe_80010890": "exe_equip_status",
    "exe_800117DC": "exe_equip_status",
    "exe_800117BC": "exe_equip_banner",   # 200 px top equip prompt & uses bar
    "exe_800117A8": "exe_equip_banner",
    "exe_800117E8": "exe_hit_rate",       # 96 px combat hit-rate box (0x8002B050)
    # Memory Card sub-boxes
    "exe_80011AEC": "exe_memcard_hdr",    # 96 px at 0x8002D230
    "exe_80011B18": "exe_memcard_slot",   # 176 px at 0x8002D340
    "exe_80011B3C": "exe_memcard_slot",
    # Carried only by enemy units that never open the equip screen: drawn in the 12 px font alone (MACH.BIN +0x20)
    "weapon_63": "weapon_name_enemy",
    "weapon_64": "weapon_name_enemy",
    "weapon_65": "weapon_name_enemy",
}

# Worst-case variable substitutions for width measurement (matching references/pipeline.md §Checks)
PRINTF_WIDEST: dict[str, str] = {
    "%4d": " 100",
    "%3d": "999",
    "%-2d": "15",
    "%2d": "99",
    "%d": "99",
}


def box_group(entry: dict) -> str:
    return EXE_GROUP_MAP.get(entry["id"], entry["box"])


def _expand_vars(text: str, entry_id: str) -> str:
    s = text.replace("{nl}", "\n")
    s = CTRL_RE.sub("", s)
    for k, v in PRINTF_WIDEST.items():
        s = s.replace(k, v)
    if "%s" in s:
        if entry_id == "exe_80011C94":
            s = s.replace("%s", "Attack×2")
        elif entry_id == "exe_80011CCC":
            s = s.replace("%s", "Fortress")
        elif entry_id == "exe_80011B18":
            # line 1 %s = stage_region, line 2 %s = stage_title
            parts = s.split("%s")
            if len(parts) == 3:
                s = parts[0] + "Fortress" + parts[1] + "The Final Battle" + parts[2]
            else:
                s = s.replace("%s", "Fortress")
        else:
            s = s.replace("%s", "SampleName")
    return s.replace("\t", " ").replace("\r", "").replace("\n", "\\n")


def load_script_entries(script_dir: Path) -> list[dict]:
    out: list[dict] = []
    for p in sorted(script_dir.rglob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        for e in doc["entries"]:
            if e.get("status") == "data" or e["box"].startswith("fmv_"):  # subtitles have no game box; batches.py gates them
                continue
            out.append(e)
    return out


def export_text_tsv(script_dir: Path, out_path: Path, lang: str = "en") -> int:
    entries = load_script_entries(script_dir)
    lines: list[str] = []
    for e in entries:
        grp = box_group(e)
        jp = _expand_vars(e["jp"], e["id"])
        # {clr} empties the box: one row per page, since only a page is on screen at once
        pages = [_expand_vars(p, e["id"]) for p in (e.get(lang) or "").split("{clr}")]
        for n, en in enumerate([p for p in pages if p] or [""], 1):
            lines.append(f"{e['id']}{f'~{n}' if n > 1 else ''}\t{grp}\t{jp}\t{en}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return len(entries)


def check_px_budgets(text_path: Path, boxes_path: Path) -> list[str]:
    """Check every translated line in 'px' groups against exact VWF12/VWF8 pixel widths and max lines."""
    budgets: dict[str, tuple[str, int, int | None]] = {}
    for raw in boxes_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        cols = raw.split("\t")
        grp, wrap, lim, _shot, *rest = cols
        note = rest[0] if rest else ""
        m_lines = re.search(r"lines<=(\d+)", note)
        max_lines = int(m_lines.group(1)) if m_lines else None
        budgets[grp] = (wrap, int(lim), max_lines)

    errs: list[str] = []
    for raw in text_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        eid, grp, _jp, en = raw.split("\t")[:4]
        if not en or grp not in budgets:
            continue
        wrap, max_px, max_lines = budgets[grp]
        if wrap != "px":
            continue
        measure = font_mod.vwf8_width if grp == "weapon_name" else font_mod.vwf12_width
        lines = en.split("\\n")
        if max_lines is not None and len(lines) > max_lines:
            errs.append(f"{eid} ({grp}): {len(lines)} lines > max {max_lines}")
        for li, ln in enumerate(lines):
            w = measure(ln)
            lim = max_px - 12 if (grp in ("tak_dialogue_bot", "tak_dialogue_top", "tak_bio", "tak_glossary") and max_lines and li == max_lines - 1) else max_px
            if w > lim:
                errs.append(f"{eid} ({grp}) line {li + 1}: {w}px > {lim}px ({ln!r})")
    return errs


def export_qa_text_tsv(script_dir: Path, out_path: Path, lang: str = "en") -> int:
    """Export one row per string ID with header 'id\\tgroup\\tjp\\ten' for qa_gate.py --export scoping."""
    lines: list[str] = ["id\tgroup\tjp\ten"]
    count = 0
    for p in sorted(script_dir.rglob("*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        for e in doc["entries"]:
            if e.get("status") == "data":
                continue
            grp = box_group(e)
            jp = (e.get("jp") or "").replace("\t", " ").replace("\r", "").replace("\n", "\\n")
            en = (e.get(lang) or "").replace("\t", " ").replace("\r", "").replace("\n", "\\n")
            lines.append(f"{e['id']}\t{grp}\t{jp}\t{en}")
            count += 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return count


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export TEXT.tsv for boxes.py and check VWF pixel budgets.")
    ap.add_argument("--script", type=Path, default=ROOT / "script")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--out", type=Path, default=ROOT / "work/qa/text.tsv")
    ap.add_argument("--qa-out", type=Path, default=None, help="also write qa_gate.py --export TSV (with id/en header)")
    ap.add_argument("--check", type=Path, default=None, help="also run VWF pixel-width lint against docs/boxes.tsv")
    args = ap.parse_args(argv)

    count = export_text_tsv(args.script, args.out, lang=args.lang)
    print(f"exported {count} text entries -> {args.out}")
    if args.qa_out:
        qcount = export_qa_text_tsv(args.script, args.qa_out, lang=args.lang)
        print(f"exported {qcount} qa text entries -> {args.qa_out}")
    if args.check:
        errs = check_px_budgets(args.out, args.check)
        for e in errs[:30]:
            print("PX_OVER:", e)
        if errs:
            print(f"px check failed: {len(errs)} problems")
            return 1
        print("px check ok: 0 problems")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
