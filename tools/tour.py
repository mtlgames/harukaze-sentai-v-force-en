"""Phase 8 QA tour runner for Harukaze Sentai V-Force (PS1, 3 discs).

Built on $SKILL/scripts/pool.py: runs cold-boot emulator scenes with textcover_hook.lua,
stress saves, Disc 1-3 FMV subtitle shots, and the full 25-script TAK string viewer, then
builds readable contact sheets (menus 1:1, graphics/stress/dialogue zoomed 2x-3x) under --out.

Usage:
    # Full English QA tour + text coverage logs:
    python -X utf8 tools/tour.py --rom build/vforce_en_disc1.cue --out work/qa/tour --cover work/qa/cover

    # Original Japanese reference tour (gameplay/menus/graphics/stress/FMV):
    python -X utf8 tools/tour.py --rom "rom/Harukaze Sentai V-Force (Japan) (Disc 1).cue" \\
        --rom2 "rom/Harukaze Sentai V-Force (Japan) (Disc 2).cue" \\
        --rom3 "rom/Harukaze Sentai V-Force (Japan) (Disc 3).cue" \\
        --out work/qa/tour_jp --no-viewer

    # Selective re-tour of specific groups (from qa_gate.py scope):
    python -X utf8 tools/tour.py --rom build/vforce_en_disc1.cue --out work/qa/tour --cover work/qa/cover --only menus_title tak_000
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

from skill import SKILL as _SKILL  # noqa: E402
SKILL = Path(_SKILL)
if str(SKILL / "scripts") not in sys.path:
    sys.path.append(str(SKILL / "scripts"))

import pool as pool_mod  # noqa: E402
import tak as tak_mod  # noqa: E402
import tbl as tbl_mod  # noqa: E402
from debug import save as save_mod  # noqa: E402
from debug import viewer as viewer_mod  # noqa: E402

PY = [sys.executable, "-X", "utf8"]
EMU = str(SKILL / "scripts" / "emu.py")
SHEET = str(SKILL / "scripts" / "sheet.py")
WARP = str(ROOT / "tools" / "debug" / "warp.lua")
TCHOOK = str(ROOT / "tools" / "debug" / "textcover_hook.lua")
VIEWER_LUA = str(ROOT / "tools" / "debug" / "string_viewer.lua")

# Crop presets on 320x240 native PS1 framebuffer:
# Dialogue portrait box (win[3]: x=96,y=152,w=208,h=64 -> with frame 88,144,224,80)
CROP_DLG = "88,144,224,80"
# Wide bio/glossary box (x=16,y=56,w=288,h=160 -> with frame 8,48,304,176)
CROP_GLOSSARY = "8,48,304,176"
# Bio/short wide box (top 80px of glossary box: 8,48,304,80)
CROP_BIO = "8,48,304,80"

# Gameplay scene definitions: (group, scene_name, disc, frames, sav_name_or_None)
SCENE_JOBS: list[tuple[str, str, int, int, str | None]] = [
    # Title, boot, options & secret cheat
    ("menus_title", "splash_ving", 1, 2000, None),
    ("menus_title", "title_screen", 1, 2500, None),
    ("menus_title", "title_menu", 1, 2500, None),
    ("menus_title", "title_load", 1, 3000, None),
    ("menus_title", "title_resume_empty", 1, 3000, None),
    ("menus_title", "options_menu", 1, 3000, None),
    ("menus_title", "options_bio_entry", 1, 4000, None),
    ("menus_title", "options_glossary_entry", 1, 3500, None),
    ("menus_title", "secret_cheat", 1, 5000, None),

    # Multi-page Options lists (all 55 movies, 15 BGM, 28 bios, 36 glossary)
    ("menus_options", "options_movie_pages", 1, 4500, None),
    ("menus_options", "options_bgm_pages", 1, 4000, None),
    ("menus_options", "options_bios_pages", 1, 4200, None),
    ("menus_options", "options_glossary_pages", 1, 4400, None),

    # Pre-stage story, prep menu, equip screens
    ("menus_equip", "stage01_opening", 1, 3500, None),
    ("menus_equip", "stage01_dialogue", 1, 4500, None),
    ("menus_equip", "stage02_prep", 1, 4000, None),
    ("menus_equip", "stage02_equip", 1, 4500, None),
    ("menus_equip", "stage02_equip_detail", 1, 4500, None),
    ("menus_equip", "stage14_equip_detail", 1, 6500, None),

    # Tactical map actions, combat, config, options
    ("menus_battle", "stage01_map", 1, 5500, None),
    ("menus_battle", "map_move", 1, 5000, None),
    ("menus_battle", "map_attack_weapon", 1, 5000, None),
    ("menus_battle", "map_combat_preview", 1, 5000, None),
    ("menus_battle", "map_combat_battle", 1, 5500, None),
    ("menus_battle", "map_sysmenu", 1, 5000, None),
    ("menus_battle", "map_objective", 1, 5000, None),
    ("menus_battle", "map_suspend", 1, 5000, None),
    ("menus_battle", "map_config", 1, 5000, None),

    # Config cycle, all 10 option descriptions, Force List pages, Critical/Buff badges, Suspend confirm, Table/Terrain sweeps
    ("menus_config_opt", "map_config_cycle", 1, 6500, None),
    ("menus_config_opt", "map_option_all", 1, 7000, None),
    ("menus_config_opt", "map_option_all2", 1, 7000, None),
    ("menus_config_opt", "map_option_all3", 1, 7000, None),
    ("menus_forcelist", "map_forcelist_pages", 1, 7500, None),
    ("menus_combat_fx", "map_combat_critical", 1, 7000, None),
    ("menus_combat_fx", "map_buff_badges", 1, 6000, None),
    ("menus_flow", "map_suspend_confirm", 1, 6500, None),
    ("menus_flow", "disc_swap_prompt", 1, 5000, "stress_late_stage.mcd"),
    ("menus_flow", "stress_unformatted", 1, 4500, "stress_unformatted.mcd"),
    ("tables_sweep", "table_sweep", 1, 9000, None),

    # Flow & Ending screens
    ("menus_flow", "stage_clear_banner", 1, 5500, None),
    ("menus_flow", "stage_clear", 1, 5500, None),
    ("menus_flow", "data_save", 1, 5500, None),
    ("menus_flow", "game_over", 1, 5500, None),
    ("menus_flow", "stage15_clear", 1, 6500, None),

    # All 15 stage maps (terrain names, enemy units, pilots, stage titles)
    ("stages_1_8", "stage02_map", 1, 6500, None),
    ("stages_1_8", "stage03_map", 1, 5500, None),
    ("stages_1_8", "stage04_map", 1, 5500, None),
    ("stages_1_8", "stage05_map", 1, 5500, None),
    ("stages_1_8", "stage06_map", 1, 5500, None),
    ("stages_1_8", "stage07_map", 1, 5500, None),
    ("stages_1_8", "stage08_map", 1, 5500, None),
    ("stages_9_15", "stage09_map", 1, 5500, None),
    ("stages_9_15", "stage10_map", 1, 5500, None),
    ("stages_9_15", "stage11_map", 1, 5500, None),
    ("stages_9_15", "stage12_map", 1, 5500, None),
    ("stages_9_15", "stage13_map", 1, 7000, None),
    ("stages_9_15", "stage14_map", 1, 5500, None),
    ("stages_9_15", "stage15_map", 1, 6000, None),

    # Graphics-text cold-boot proofs (all 6 STS_BG screens G04-G09)
    ("graphics_sts", "status_overview", 1, 5000, None),
    ("graphics_sts", "status_unit", 1, 5000, None),
    ("graphics_sts", "status_pilot", 1, 5000, None),
    ("graphics_sts", "status_weapon", 1, 5000, None),
    ("graphics_sts", "status_option", 1, 5000, None),
    ("graphics_sts", "map_forcelist", 1, 5000, None),

    # Stress saves (all 9 slots + remaining 6 stages, Lv 99 / 999 kills on Disc 3 Stage 14, Lv 1 / 0 kills on Disc 1 Stage 1)
    ("stress_saves", "stress_load_pages", 1, 4500, "stress_all9slots.mcd"),
    ("stress_saves", "stress_load_other", 1, 4500, "stress_stages_other.mcd"),
    ("stress_saves", "stress_save_pages", 1, 6500, "stress_all9slots.mcd"),
    ("stress_stats", "stress_max_overview", 3, 7500, "stress_late_stage.mcd"),
    ("stress_stats", "stress_max_pilot", 3, 7500, "stress_late_stage.mcd"),
    ("stress_stats", "stress_max_weapon", 3, 7500, "stress_late_stage.mcd"),
    ("stress_stats", "stress_min_pilot", 1, 6500, "stress_minstats.mcd"),

    # FMV subtitle overlay shots across Discs 1, 2, 3
    ("fmv_subs", "fmv_vf070_op", 1, 8500, None),
    ("fmv_subs", "fmv_vf064_s1", 1, 6500, None),
    ("fmv_subs", "fmv_disc2_p2", 2, 6500, None),
    ("fmv_subs", "fmv_vf052_ed", 3, 8500, None),
]

# Boxes that render in the wide 288px box (win[1]/win[2]/glossary) vs 208px portrait dialogue box (win[3]/win[4])
WIDE_TAK_BOXES = {"tak_objective", "tak_center", "tak_prestage", "tak_bio", "tak_glossary", "tak_debug"}


def _file_sha(path: Path) -> str:
    if not path.exists():
        return "missing"
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def _make_sheet(shots: list[Path], out_png: Path, *, cols: int = 3, div: int = 1, zoom: int = 1, crop: str | None = None) -> None:
    if not shots:
        return
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cmd = PY + [SHEET, *[str(p) for p in shots], "--out", str(out_png), "--cols", str(cols), "--div", str(div)]
    if crop:
        cmd += ["--crop", crop]
    if zoom > 1:
        cmd += ["--zoom", str(zoom)]
    subprocess.run(cmd, check=True)


def _chunked_sheets(shots: list[Path], out_dir: Path, prefix: str, per_sheet: int, **kwargs) -> list[Path]:
    made: list[Path] = []
    for k in range(0, len(shots), per_sheet):
        idx = k // per_sheet + 1
        name = f"{prefix}.png" if len(shots) <= per_sheet else f"{prefix}_{idx:02d}.png"
        out_png = out_dir / name
        _make_sheet(shots[k : k + per_sheet], out_png, **kwargs)
        made.append(out_png)
    return made


def run_scene_job(
    job: tuple[str, str, int, int, str | None],
    roms: dict[int, Path],
    run_root: Path,
    use_cover: bool,
) -> int:
    group, scene, disc, frames, sav_name = job
    rom = roms[disc]
    out_dir = run_root / group / scene
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_png in out_dir.glob("*.png"):
        old_png.unlink()
    cmd = PY + [
        EMU, str(rom), "--out", str(out_dir),
        "--script", WARP,
        "--var", f"SCENE={scene!r}",
        "--frames", str(frames), "--smoke",
    ]
    if use_cover:
        cmd += ["--debugger", "--script", TCHOOK]
    if sav_name:
        cmd += ["--sav", str(ROOT / "work" / "saves" / sav_name)]
    timeout = 240 if disc > 1 or scene.startswith("fmv_") else 150
    code = pool_mod.run_cmd(cmd, out_dir / "runner.log", timeout=timeout)
    if code != 0:
        return code
    if not (out_dir / "final.png").exists() and not list(out_dir.glob("*.png")):
        return 2
    return 0


def build_viewer_blocks(rom1: Path) -> list[tuple[str, int, str, list[tuple[str, str, bytes]]]]:
    """Build all 25 TAK script viewer blocks matching build/strings.tsv canonical IDs.

    Routes each TAK string to its actual game box width ('glossary' 288px for tak_objective/center/prestage/
    bio/glossary/debug, 'dialogue' 208px for portrait dialogue/choice/demo/unit_select/stage_title).
    """
    bpe_bytes = viewer_mod.read_iso_file_from_cue(rom1, "TALK/TALK.BPE")
    blocks: list[tuple[str, int, str, list[tuple[str, str, bytes]]]] = []
    for jpath in sorted((ROOT / "script" / "talk").glob("tak_*.json")):
        doc = json.loads(jpath.read_text(encoding="utf-8"))
        sc = int(doc["script"])
        off, comp_len = struct.unpack_from("<II", bpe_bytes, sc * 8)
        tak_bytes = viewer_mod._bpe_decode(bpe_bytes[off : off + comp_len])
        rows = viewer_mod.parse_tak_strings(tak_bytes)
        entries_by_idx = doc["entries"]
        dlg_items: list[tuple[str, str, bytes]] = []
        wide_items: list[tuple[str, str, bytes]] = []
        for idx, _off, raw in rows:
            entry = entries_by_idx[idx] if idx < len(entries_by_idx) else None
            # Skip control-code-only / untranslated entries (absent from build/strings.tsv)
            if entry is not None and not entry.get("en"):
                continue
            hid = f"{0x01000000 | (sc << 12) | idx:08X}"
            box_grp = entry["box"] if entry is not None else "tak_dialogue_bot"
            # For viewer preview only, strip one leading {nl} (0x40) from continuation strings
            # that match original JP's leading {nl} so isolated viewer boxes don't show a blank row 1.
            disp_raw = raw
            if entry is not None and entry.get("jp", "").startswith("{nl}") and entry.get("en", "").startswith("{nl}") and disp_raw.startswith(b"\x40"):
                disp_raw = disp_raw[1:]
            item = (hid, f"t{sc:03d}_{idx:03d}", disp_raw)
            if box_grp in WIDE_TAK_BOXES:
                wide_items.append(item)
            else:
                dlg_items.append(item)
        chunk_sz = 65
        for box_name, items in (("dialogue", dlg_items), ("glossary", wide_items)):
            if not items:
                continue
            for k in range(0, len(items), chunk_sz):
                sub_idx = k // chunk_sz + 1
                suffix = f"_{box_name[0]}{sub_idx}" if (len(items) > chunk_sz or (dlg_items and wide_items)) else ""
                blocks.append((f"tak_{sc:03d}{suffix}", sc, box_name, items[k : k + chunk_sz]))
    return blocks


def build_exe_viewer_block() -> tuple[str, int, str, list[tuple[str, str, bytes]]] | None:
    """Build a string-viewer block for rare EXE prompt/error/popup/terrain strings not shown on standard menus."""
    str_tsv = ROOT / "build" / "strings.tsv"
    if not str_tsv.exists():
        return None
    addr_map = dict(
        l.split("\t")[:2]
        for l in str_tsv.read_text(encoding="utf-8").splitlines()
        if l and not l.startswith("#")
    )
    table = tbl_mod.Table.load(ROOT / "tbl" / "en.tbl")
    exe_doc = json.loads((ROOT / "script" / "exe.json").read_text(encoding="utf-8"))
    # Exclude menu lists & printf templates already verified live on real screens (title_menu, action_menu, memcard_slot, terrain_box)
    skip_ids = {
        "exe_80010A0C", "exe_80010A50", "exe_80010A68", "exe_800109AC", "exe_800109D8",
        "exe_80011AEC", "exe_80011B0C", "exe_80011B18", "exe_80011B3C",
        "exe_80011C94", "exe_80011CCC", "exe_80011CD8", "exe_80011CE8", "exe_80011EA0", "exe_80011ECC",
    }
    target_boxes = {"exe_cd_prompt", "exe_memcard", "exe_title_menu", "exe_battle_menu", "exe_config_menu", "exe_battle_popup", "exe_option_name", "exe_terrain"}
    items: list[tuple[str, str, bytes]] = []
    for e in exe_doc["entries"]:
        if e.get("status") == "data" or not e.get("en") or e["box"] not in target_boxes:
            continue
        eid = e["id"]
        if eid in skip_ids or eid not in addr_map:
            continue
        txt = e["en"][4:] if e["en"].startswith("{nl}") else e["en"]
        txt = (
            txt.replace("%%", "%")
            .replace("#%c", "{cF}")
            .replace("%3d", "999")
            .replace("%4d", " 100")
            .replace("%2d", "99")
            .replace("%-2d", "15")
            .replace("%d", "3")
            .replace("%s", "Plains")
        )
        raw = table.encode(txt)
        items.append((addr_map[eid], eid, raw))
    if not items:
        return None
    return ("exe_prompts", 99, "glossary", items)


def run_viewer_block(
    block: tuple[str, int, str, list[tuple[str, str, bytes]]],
    rom1: Path,
    run_root: Path,
    is_jp: bool,
) -> int:
    bname, sc, box, items = block
    group = "exe_prompts" if sc == 99 else f"tak_{sc:03d}"
    out_dir = run_root / group / bname
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_png in out_dir.glob("*.png"):
        old_png.unlink()
    batch_lua = out_dir / "batch.lua"
    viewer_mod.write_batch_lua(batch_lua, items)
    frames = 4200 + len(items) * 200
    cmd = PY + [
        EMU, str(rom1), "--out", str(out_dir),
        "--script", VIEWER_LUA,
        "--var", f"VIEW_FILE={str(batch_lua).replace(os.sep, '/')!r}",
        "--var", f"VIEW_BOX={box!r}",
        "--var", f"PAUSE_BYTE={0x2C if is_jp else 0x7C}",
        "--frames", str(frames), "--smoke",
    ]
    code = pool_mod.run_cmd(cmd, out_dir / "runner.log", timeout=240)
    if code != 0:
        return code
    log_txt = (out_dir / "log.txt").read_text(encoding="utf-8", errors="replace")
    if "VIEWER_DONE" not in log_txt:
        return 3
    return 0


def assemble_sheets(run_root: Path, out_root: Path, only: set[str] | None, include_viewer: bool) -> int:
    """Assemble contact sheets from raw emulator frames into out_root/<group>/sheet*.png."""
    count = 0

    def want(group: str) -> bool:
        return (not only) or (group in only)

    def finals(group: str, scenes: list[str]) -> list[Path]:
        res = []
        for s in scenes:
            p = run_root / group / s / "final.png"
            if p.exists():
                res.append(p)
        return res

    def glob_shots(group: str, scene: str, pattern: str) -> list[Path]:
        d = run_root / group / scene
        return sorted(d.glob(pattern)) if d.exists() else []

    # Every full-frame gameplay/menu/stage/stress/table sheet uses cols=1, zoom=2, max 3 tiles/sheet (640x1448 -> paired EN|JP 1284x1448):
    # zero Vision API downscaling, every single 8px/12px glyph readable at full 2x scale!
    def full_2x(shots: list[Path], group: str, prefix: str = "sheet", per_sheet: int = 3) -> int:
        if not shots:
            return 0
        return len(_chunked_sheets(shots, out_root / group, prefix, per_sheet, cols=1, div=1, zoom=2))

    # 1. menus_title (9 full frames at 2x, 3/sheet; covers G01 logo, G02 wallpaper, G03 splash, title, options, bio, glossary, secret cheat)
    if want("menus_title"):
        sh = finals("menus_title", [
            "splash_ving", "title_screen", "title_menu", "title_load", "title_resume_empty",
            "options_menu", "options_bio_entry", "options_glossary_entry", "secret_cheat",
        ])
        count += full_2x(sh, "menus_title", "sheet", 3)

    # 2. menus_options (all multi-page lists at 2x)
    if want("menus_options"):
        mov = glob_shots("menus_options", "options_movie_pages", "opt_p*.png")
        rest = (
            glob_shots("menus_options", "options_bgm_pages", "opt_p*.png")
            + glob_shots("menus_options", "options_bios_pages", "opt_p*.png")
            + glob_shots("menus_options", "options_glossary_pages", "opt_p*.png")
        )
        count += full_2x(mov, "menus_options", "movies_sheet", 3)
        count += full_2x(rest, "menus_options", "bgm_bios_glossary_sheet", 3)

    # 3. menus_equip (2x full frames: opening, dialogue, prep, equip, equip_detail Stage 2 & 14)
    if want("menus_equip"):
        sh = finals("menus_equip", [
            "stage01_opening", "stage01_dialogue", "stage02_prep",
            "stage02_equip", "stage02_equip_detail", "stage14_equip_detail",
        ])
        count += full_2x(sh, "menus_equip", "sheet", 3)

    # 4. menus_battle (2x full frames: map, move, weapon, combat preview, battle, sysmenu, objective, suspend, config)
    if want("menus_battle"):
        sh = finals("menus_battle", [
            "stage01_map", "map_move", "map_attack_weapon", "map_combat_preview",
            "map_combat_battle", "map_sysmenu", "map_objective", "map_suspend", "map_config",
        ])
        count += full_2x(sh, "menus_battle", "sheet", 3)

    # 5. menus_config_opt (2x full frames: all Config submenus + all 10 Option names/descriptions)
    if want("menus_config_opt"):
        cfg = glob_shots("menus_config_opt", "map_config_cycle", "cfg_*.png")
        opt = (
            glob_shots("menus_config_opt", "map_option_all", "opt_s*.png")
            + glob_shots("menus_config_opt", "map_option_all2", "opt_s*.png")
            + glob_shots("menus_config_opt", "map_option_all3", "opt_s*.png")
        )
        count += full_2x(cfg, "menus_config_opt", "config_sheet", 3)
        count += full_2x(opt, "menus_config_opt", "options_all_sheet", 3)

    # 6. menus_forcelist (2x full frames: all 6 Force List pages)
    if want("menus_forcelist"):
        fl = glob_shots("menus_forcelist", "map_forcelist_pages", "fl_p*.png")
        count += full_2x(fl, "menus_forcelist", "sheet", 3)

    # 7. menus_combat_fx (CRITICAL/DAMAGE + Buff HUD at 2x)
    if want("menus_combat_fx"):
        crit = glob_shots("menus_combat_fx", "map_combat_critical", "crit_*.png")
        buff = glob_shots("menus_combat_fx", "map_buff_badges", "buff_*.png")
        count += full_2x(crit[:6], "menus_combat_fx", "critical_sheet", 3)
        count += full_2x(buff, "menus_combat_fx", "buffs_sheet", 2)

    # 8. menus_flow (2x full frames: Stage Clear, Save, Game Over, Stage 15, Suspend confirm, Disc Swap, Unformatted)
    if want("menus_flow"):
        sh = (
            finals("menus_flow", ["stage_clear_banner", "stage_clear", "data_save", "game_over", "stage15_clear"])
            + glob_shots("menus_flow", "map_suspend_confirm", "susp_*.png")
            + glob_shots("menus_flow", "disc_swap_prompt", "disc_swap.png")
            + glob_shots("menus_flow", "stress_unformatted", "unfmt_*.png")
        )
        count += full_2x(sh, "menus_flow", "sheet", 3)

    # 8b. tables_sweep (all 93 weapons in live Status screens at 2x, 3 screens per sheet)
    if want("tables_sweep"):
        wp = glob_shots("tables_sweep", "table_sweep", "tbl_wp_*.png")
        count += full_2x(wp, "tables_sweep", "weapons_sheet", 3)

    # 9. stages_1_8 & stages_9_15 (all 14 stage maps at 2x, 3/sheet)
    if want("stages_1_8"):
        sh = finals("stages_1_8", [f"stage{i:02d}_map" for i in range(2, 9)])
        count += full_2x(sh, "stages_1_8", "sheet", 3)
    if want("stages_9_15"):
        sh = finals("stages_9_15", [f"stage{i:02d}_map" for i in range(9, 16)])
        count += full_2x(sh, "stages_9_15", "sheet", 3)

    # 10. graphics_sts (all 6 STS_BG screens G04-G09 at 2x)
    if want("graphics_sts"):
        s1 = finals("graphics_sts", ["status_overview", "status_unit", "status_pilot"])
        s2 = finals("graphics_sts", ["status_weapon", "status_option", "map_forcelist"])
        count += full_2x(s1, "graphics_sts", "sts_0_2_sheet", 3)
        count += full_2x(s2, "graphics_sts", "sts_3_5_sheet", 3)

    # 11. stress_saves & stress_stats (all 9 slots + remaining 6 stages + Lv 99/1 stats at 2x)
    if want("stress_saves"):
        lp = glob_shots("stress_saves", "stress_load_pages", "sav_p*.png")
        lo = glob_shots("stress_saves", "stress_load_other", "sav_p*.png")
        sp = glob_shots("stress_saves", "stress_save_pages", "sav_p*.png")
        all_sav = lp + lo + sp
        count += full_2x(all_sav, "stress_saves", "sheet", 3)

    if want("stress_stats"):
        st = finals("stress_stats", ["stress_max_overview", "stress_max_pilot", "stress_max_weapon", "stress_min_pilot"])
        count += full_2x(st, "stress_stats", "sheet", 2)

    # 12. fmv_subs (Disc 1 OP + Stage 1, Disc 2 Prologue 2, Disc 3 Ending Credits at 2x)
    if want("fmv_subs"):
        op = glob_shots("fmv_subs", "fmv_vf070_op", "fmv_op_*.png")
        s1 = glob_shots("fmv_subs", "fmv_vf064_s1", "fmv_s1_*.png")
        p2 = glob_shots("fmv_subs", "fmv_disc2_p2", "fmv_p2_*.png")
        ed = glob_shots("fmv_subs", "fmv_vf052_ed", "fmv_ed_*.png")
        if op:
            count += full_2x(op, "fmv_subs", "op_vf070_sheet", 3)
        if s1:
            count += full_2x(s1, "fmv_subs", "s1_vf064_sheet", 3)
        if p2:
            count += full_2x(p2, "fmv_subs", "d2_p2_sheet", 3)
        if ed:
            count += full_2x(ed, "fmv_subs", "d3_ed_vf052_sheet", 3)

    # 13. TAK & EXE prompt string-viewer zoomed text-box crop sheets
    if include_viewer:
        ep_dir = run_root / "exe_prompts"
        if ep_dir.is_dir() and want("exe_prompts"):
            shots = sorted(ep_dir.glob("*/s*.png"))
            if shots:
                count += len(_chunked_sheets(shots, out_root / "exe_prompts", "sheet", 12, cols=2, div=1, zoom=2, crop=CROP_BIO))
        for d in sorted(run_root.glob("tak_*")):
            if not d.is_dir():
                continue
            group = d.name
            if not want(group):
                continue
            sc = int(group.split("_")[1])
            dlg_shots: list[Path] = []
            wide_shots: list[Path] = []
            for sub in sorted(d.iterdir()):
                if not sub.is_dir():
                    continue
                is_wide = sub.name.endswith(("_g1", "_g2", "_g3")) or sc in (18, 23, 24, 28)
                target_list = wide_shots if is_wide else dlg_shots
                target_list.extend(sorted(sub.glob("s*.png")))
            if dlg_shots:
                count += len(_chunked_sheets(dlg_shots, out_root / group, "sheet", 16, cols=2, div=1, zoom=2, crop=CROP_DLG))
            if wide_shots:
                crop_box = CROP_GLOSSARY if sc in (18, 24, 28) else CROP_BIO
                per = 8 if sc in (18, 24, 28) else 12
                pfx = "wide_sheet" if dlg_shots else "sheet"
                count += len(_chunked_sheets(wide_shots, out_root / group, pfx, per, cols=2, div=1, zoom=2, crop=crop_box))

    return count


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", default="build/vforce_en_disc1.cue", help="Disc 1 .cue path")
    ap.add_argument("--rom2", default=None, help="Disc 2 .cue path (default: derived from --rom)")
    ap.add_argument("--rom3", default=None, help="Disc 3 .cue path (default: derived from --rom)")
    ap.add_argument("--out", default="work/qa/tour", help="output directory for contact sheets")
    ap.add_argument("--cover", default=None, help="directory for textcover logs (enables textcover_hook.lua)")
    ap.add_argument("--jobs", type=int, default=4, help="parallel emulator workers (default 4)")
    ap.add_argument("--no-viewer", action="store_true", help="skip TAK string-viewer sweep (e.g. JP reference tour)")
    ap.add_argument("--only", nargs="*", help="only run/rebuild these groups")
    ap.add_argument("--force", action="store_true", help="ignore skip markers and rerun")
    a = ap.parse_args(argv)

    rom1 = (ROOT / a.rom).resolve()
    rom2 = (ROOT / a.rom2).resolve() if a.rom2 else Path(str(rom1).replace("disc1", "disc2").replace("Disc 1", "Disc 2"))
    rom3 = (ROOT / a.rom3).resolve() if a.rom3 else Path(str(rom1).replace("disc1", "disc3").replace("Disc 1", "Disc 3"))
    for d, p in ((1, rom1), (2, rom2), (3, rom3)):
        if not p.exists():
            sys.exit(f"missing Disc {d} image: {p}")

    is_jp = "Japan" in rom1.name or "rom" in rom1.parent.name
    use_cover = bool(a.cover) and not is_jp
    out_root = (ROOT / a.out).resolve()
    run_root = (ROOT / a.cover).resolve() if a.cover else (out_root / "_runs")
    only = set(a.only) if a.only else None

    print(f"tour ROMs: D1={rom1.name} D2={rom2.name} D3={rom3.name} (cover={'ON' if use_cover else 'OFF'}, viewer={'OFF' if a.no_viewer else 'ON'})")

    # Ensure stress saves exist
    save_mod.make_stress_saves(ROOT / "work" / "saves" / "base.mcd", ROOT / "work" / "saves")

    # Snapshot build/strings.tsv into cover root so textcover.py stays valid across rebuilds
    if use_cover and (ROOT / "build" / "strings.tsv").exists():
        run_root.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "build" / "strings.tsv", run_root / "strings.tsv")

    rom_key = f"{_file_sha(rom1.with_suffix('.bin'))}:{_file_sha(Path(WARP))}:{_file_sha(Path(TCHOOK))}"
    roms = {1: rom1, 2: rom2, 3: rom3}

    # 1. Run gameplay/menu/graphics/stress/FMV scenes
    scene_list = [j for j in SCENE_JOBS if (not only) or (j[0] in only)]
    scene_map = {f"{j[0]}/{j[1]}": j for j in scene_list}
    if scene_map:
        res = pool_mod.run_pool(
            list(scene_map.keys()),
            lambda k: run_scene_job(scene_map[k], roms, run_root, use_cover),
            workers=a.jobs,
            key=None if a.force else (lambda k: f"{rom_key}:{scene_map[k]}"),
            marker=lambda k: run_root / scene_map[k][0] / scene_map[k][1] / ".done",
        )
        failed = {k: v for k, v in res.items() if v.startswith("FAIL")}
        if failed:
            for k, m in failed.items():
                print(f"FAIL scene {k}: {m}", file=sys.stderr)
            return 1

    # 2. Run TAK & EXE-prompt string-viewer blocks
    if not a.no_viewer:
        all_blocks = build_viewer_blocks(rom1)
        ep_blk = build_exe_viewer_block()
        if ep_blk is not None:
            # Split exe_prompts into <=50-item blocks for fast runs
            bname, sc, box, items = ep_blk
            for k in range(0, len(items), 50):
                all_blocks.append((f"{bname}_p{k // 50 + 1}", sc, box, items[k : k + 50]))
        blocks = [b for b in all_blocks if (not only) or (("exe_prompts" if b[1] == 99 else f"tak_{b[1]:03d}") in only)]
        bmap = {b[0]: b for b in blocks}
        if bmap:
            vkey = f"{_file_sha(rom1.with_suffix('.bin'))}:{_file_sha(Path(VIEWER_LUA))}"
            res = pool_mod.run_pool(
                list(bmap.keys()),
                lambda k: run_viewer_block(bmap[k], rom1, run_root, is_jp),
                workers=a.jobs,
                key=None if a.force else (lambda k: f"{vkey}:{k}:{len(bmap[k][3])}"),
                marker=lambda k: run_root / ("exe_prompts" if bmap[k][1] == 99 else f"tak_{bmap[k][1]:03d}") / k / ".done",
            )
            failed = {k: v for k, v in res.items() if v.startswith("FAIL")}
            if failed:
                for k, m in failed.items():
                    print(f"FAIL viewer {k}: {m}", file=sys.stderr)
                return 1

    # 3. Assemble contact sheets
    n_sheets = assemble_sheets(run_root, out_root, only, include_viewer=not a.no_viewer)
    print(f"tour done: {n_sheets} contact sheets in {out_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
