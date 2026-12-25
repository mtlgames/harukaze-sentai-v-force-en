"""Extract all text from Harukaze Sentai V-Force (PS1) to script/*.json via tbl/jp.tbl, and verify roundtrip + coverage.

Sources (byte-identical across Disc 1, 2, 3):
  - SLPS_005.78  -> script/exe.json          (.rdata + .sdata strings with pointer/lui/gp xrefs)
  - TALK/TALK.BPE -> script/talk/tak_NNN.json (25 TAK\\0 scripts; 22 contain 1,198 string instructions)
  - ETC/MACH.BIN  -> script/mach.json        (93 records × 44 B, 18-byte NUL-padded name field)
  - ETC/PILOT.BIN -> script/pilot.json       (48 records × 32 B, 18-byte NUL-padded name field)
  - ETC/WEAPON.BIN -> script/weapon.json     (94 records × 34 B, 18-byte NUL-padded name field)

Usage:
    python -X utf8 tools/extract.py             # write missing script/*.json (refuses to overwrite existing files)
    python -X utf8 tools/extract.py --force     # overwrite script/*.json cleanly from original disc
    python -X utf8 tools/extract.py --verify    # verify roundtrip + full range coverage against unpacked disc
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import bpe
import build
import tak as tak_mod
import tbl as tbl_mod

EXE_BASE = 0x80010000
EXE_HDR = 0x800
EXE_GP = 0x80067C84
EXE_CODE_RANGE = (0x80012F40, 0x80053620)
EXE_RDATA_TEXT_RANGES = (
    (0x80010000, 0x80010618),
    (0x800107DC, 0x80011F60),
)
EXE_SDATA_RANGE = (0x80067CC0, 0x80067F64)

# Verified jump tables embedded inside .rdata (not strings)
EXE_JUMP_TABLES = (
    (0x80010108, 0x8001018C),
    (0x80010618, 0x800107DC),
    (0x80010810, 0x80010828),
    (0x800108A0, 0x800108B4),
    (0x80011BC0, 0x80011C04),
    (0x80011CB8, 0x80011CCC),
)

# Verified non-text (data/magic/filename/debug/format-only) addresses in SLPS_005.78
EXE_DATA_NOTES: dict[int, str] = {
    0x80010000: "asset path",
    0x80010010: "asset path",
    0x80010020: "asset path",
    0x80010030: "asset path",
    0x80010040: "asset path",
    0x80010050: "asset path",
    0x80010060: "asset path",
    0x80010070: "asset path",
    0x80010080: "asset path",
    0x80010090: "asset path",
    0x800100A0: "asset path",
    0x800100B0: "asset path",
    0x800100C0: "asset path format",
    0x800100D4: "asset path",
    0x800100E4: "asset path",
    0x800100F4: "asset path format",
    0x8001018C: "asset path",
    0x8001019C: "asset path",
    0x800101AC: "asset path",
    0x800101CC: "magic DISK.ID strcmp signature - DO NOT TRANSLATE",
    0x80010350: "debug printf",
    0x800105E8: "debug printf",
    0x800105FC: "debug printf",
    0x800107DC: "dev asset path format (TALK.TP)",
    0x800107F0: "debug printf",
    0x800107FC: "asset path",
    0x80010828: "asset path format",
    0x8001083C: "asset path",
    0x8001084C: "asset path format",
    0x80010860: "asset path format",
    0x80010870: "asset path format",
    0x80011814: "PS1 memory card product ID (BISLPS-00578V-FORCE) - DO NOT TRANSLATE",
    0x80067DB0: "sprintf format string",
    0x80067DDC: "CD path backslash",
    0x80067DE0: "ISO9660 version suffix",
    0x80067E00: "sprintf format string",
    0x80067E08: "sprintf format string",
    0x80067E0C: "sprintf format string",
    0x80067E10: "sprintf format string",
    0x80067E18: "sprintf format string",
    0x80067E20: "sprintf format string",
    0x80067E28: "sprintf format string",
    0x80067E30: "sprintf format string",
    0x80067E58: "sprintf format string",
    0x80067E60: "sprintf format string",
    0x80067E64: "sprintf format string",
    0x80067EBC: "sprintf format string",
    0x80067EC4: "sprintf format string",
    0x80067ECC: "sprintf format string",
    0x80067ED4: "sprintf format string",
    0x80067EDC: "sprintf format string",
    0x80067EE0: "blank padding string",
    0x80067EE4: "sprintf format string",
    0x80067EEC: "sprintf format string",
    0x80067EF4: "PS1 memory card device prefix (bu00:)",
    0x80067F04: "control-code format string",
    0x80067F0C: "control-code string ($C)",
    0x80067F3C: "sprintf format string",
    0x80067F50: "sprintf format string",
}

# Verified non-string scalar/variable globals in .sdata that happen to decode as 1 printable byte
EXE_SDATA_NONSTRING_GLOBALS = frozenset((0x80067E84, 0x80067EF6, 0x80067F56))

# Verified face_id (op 0x31 arg 3) -> Japanese character name (from PILOT.BIN rec[19] + script dialogue)
FACE_SPEAKERS: dict[int, str] = {
    1: "葵　奈月", 2: "葵　奈月", 3: "葵　奈月", 4: "葵　奈月", 5: "葵　奈月", 6: "葵　奈月",
    7: "織田　雪菜", 8: "織田　雪菜", 9: "織田　雪菜", 10: "織田　雪菜", 11: "織田　雪菜", 12: "織田　雪菜",
    13: "葵　美月", 14: "葵　美月", 15: "葵　美月", 16: "葵　美月", 17: "葵　美月",
    18: "葵　華月", 19: "葵　華月", 20: "葵　華月", 21: "葵　華月", 22: "葵　華月",
    23: "吉崎　えり子",
    24: "オペレーター", 25: "オペレーター",
    26: "中本数魔将補",
    27: "葵　月影",
    28: "佐々木艦長",
    29: "板橋艦長",
    30: "村尾艦隊司令",
    31: "連邦艦長",
    32: "ＶＲＳ隊員　芦川",
    33: "ＶＲＳ隊員　永野",
    34: "ＶＲＳ隊員　大野",
    35: "ＺＡＸ艦艦長",
    36: "ブルーマリンズ",
    37: "連邦軍隊員",
    38: "Ｖフォース隊隊員",
    39: "イクト",
    40: "帝聖モラレイ",
    41: "ゲイブ総司令",
    42: "ゲルーヌ元帥",
    43: "フォッカス元帥",
    44: "ガイチ上級少将",
    45: "ギモス中将",
    46: "ステラ少将",
    47: "ダイン大佐",
    48: "ライザー少尉",
    49: "ツルギ大尉",
    50: "バスク兵",
    52: "ＶＲＳ隊員　日咲",
}

FIXED_TABLES = (
    ("ETC/MACH.BIN", "mach.json", "mach", "mach_name", 44),
    ("ETC/PILOT.BIN", "pilot.json", "pilot", "pilot_name", 32),
    ("ETC/WEAPON.BIN", "weapon.json", "weapon", "weapon_name", 34),
)

MIPS_OP_NAMES = {
    0x08: "addi",
    0x09: "addiu",
    0x0D: "ori",
    0x20: "lb",
    0x21: "lh",
    0x23: "lw",
    0x24: "lbu",
    0x25: "lhu",
    0x28: "sb",
    0x29: "sh",
    0x2B: "sw",
}


def ram_to_off(addr: int) -> int:
    return addr - EXE_BASE + EXE_HDR


def off_to_ram(off: int) -> int:
    return off - EXE_HDR + EXE_BASE


def _in_jump_table(addr: int) -> bool:
    return any(a <= addr < b for a, b in EXE_JUMP_TABLES)


def find_exe_refs(exe: bytes) -> tuple[dict[int, list[dict]], dict[int, list[dict]], dict[int, list[int]]]:
    """Find all MIPS lui+addiu/ori/load, $gp-relative, and 32-bit pointer-table references to EXE strings."""
    code_start = ram_to_off(EXE_CODE_RANGE[0])
    code_end = ram_to_off(EXE_CODE_RANGE[1])
    insns = [struct.unpack_from("<I", exe, off)[0] for off in range(code_start, code_end, 4)]

    lui_refs: dict[int, list[dict]] = {}
    gp_refs: dict[int, list[dict]] = {}

    for idx, insn in enumerate(insns):
        pc = EXE_CODE_RANGE[0] + idx * 4
        op = (insn >> 26) & 0x3F
        rs = (insn >> 21) & 0x1F
        imm = insn & 0xFFFF
        simm = imm - 0x10000 if imm >= 0x8000 else imm

        if rs == 28 and op in MIPS_OP_NAMES:
            target = (EXE_GP + simm) & 0xFFFFFFFF
            gp_refs.setdefault(target, []).append({"pc": f"0x{pc:08X}", "op": MIPS_OP_NAMES[op]})

        if op in (0x09, 0x0D, 0x20, 0x21, 0x23, 0x24, 0x25) and rs not in (0, 28, 29):
            for back in range(1, min(33, idx + 1)):
                pinsn = insns[idx - back]
                pop = (pinsn >> 26) & 0x3F
                prt = (pinsn >> 16) & 0x1F
                prd = (pinsn >> 11) & 0x1F
                if pop == 0x0F and prt == rs:
                    hi = (pinsn & 0xFFFF) << 16
                    target = (hi | imm) if op == 0x0D else ((hi + simm) & 0xFFFFFFFF)
                    if 0x80010000 <= target < 0x80068000:
                        lui_refs.setdefault(target, []).append(
                            {
                                "lui": f"0x{pc - back * 4:08X}",
                                "use": f"0x{pc:08X}",
                                "op": MIPS_OP_NAMES[op],
                            }
                        )
                    break
                if pop == 0:
                    if prd == rs and (pinsn & 0x3F) not in (0x08, 0x0C, 0x0D):
                        break
                elif pop in (0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26):
                    if prt == rs:
                        break
                elif pop == 0x03 and rs in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 24, 25) and back > 1:
                    break

    ptr_refs: dict[int, list[int]] = {}
    for r_start, r_end in ((0x80010000, 0x80012F40), (0x80053620, 0x80067F64)):
        for addr in range(r_start, r_end, 4):
            val = struct.unpack_from("<I", exe, ram_to_off(addr))[0]
            if (0x80010000 <= val < 0x80011F60) or (0x80067C84 <= val < 0x80067F64):
                ptr_refs.setdefault(val, []).append(addr)

    return lui_refs, gp_refs, ptr_refs


def _classify_exe_box(addr: int, ptr_slots: list[int]) -> str:
    if addr in EXE_DATA_NOTES:
        return "data"
    for s in ptr_slots:
        if 0x8005390C <= s <= 0x8005398C:
            return "exe_terrain"
        if 0x80053990 <= s <= 0x800539C8:
            return "exe_stage_title"
        if 0x800539D0 <= s <= 0x80053A08:
            return "exe_stage_region"
        if 0x80053A1C <= s <= 0x80053AC8:
            return "exe_option_name" if (s - 0x80053A1C) % 0x10 == 0 else "exe_option_desc"
        if 0x80053E94 <= s <= 0x80053E9C:
            return "exe_altitude"
        if 0x80054284 <= s <= 0x80054290:
            return "exe_title_menu"
        if 0x800542A8 <= s <= 0x80054458:
            return "exe_movie_list"
        if 0x80054460 <= s <= 0x800544D0:
            return "exe_bgm_list"
        if 0x800544D8 <= s <= 0x800545B0:
            return "exe_bio_list"
        if 0x800545B8 <= s <= 0x800546D0:
            return "exe_glossary_list"
        if 0x80054874 <= s <= 0x80054888:
            return "exe_config_menu"
        if 0x80067F48 <= s <= 0x80067F4C:
            return "exe_faction"

    if 0x800101BC <= addr <= 0x8001034F:
        return "exe_cd_prompt"
    if addr in (0x80010880, 0x80010890, 0x800117A8, 0x800117BC, 0x800117DC, 0x800117E8, 0x80067F10):
        return "exe_equip_ui"
    if 0x800108B4 <= addr <= 0x80010A77:
        return "exe_title_menu"
    if addr == 0x800117F8:
        return "exe_save_title"
    if 0x80011828 <= addr <= 0x80011BBF:
        return "exe_memcard"
    if 0x80011C04 <= addr <= 0x80011EDF:
        return "exe_battle_menu"
    if 0x80011EE0 <= addr <= 0x80011F5F or addr in (0x80067F30, 0x80067F5C):
        return "exe_battle_popup"
    if 0x80067E38 <= addr <= 0x80067E50:
        return "exe_option_name"
    raise ValueError(f"unclassified EXE string address 0x{addr:08X}")


def extract_exe(exe: bytes, table: tbl_mod.Table) -> dict:
    """Extract every string from SLPS_005.78 .rdata and .sdata with full xrefs and exact slot sizes."""
    lui_refs, gp_refs, ptr_refs = find_exe_refs(exe)
    entries: list[dict] = []
    seen_addrs: set[int] = set()

    def add_entry(addr: int, raw: bytes, slot_cap: int, section: str) -> None:
        if addr in seen_addrs:
            return
        seen_addrs.add(addr)
        jp, used = table.decode(raw, 0, length=len(raw))
        if used != len(raw) or table.encode(jp) != raw:
            raise ValueError(f"EXE roundtrip mismatch at 0x{addr:08X}")
        ptrs = ptr_refs.get(addr, [])
        luis = lui_refs.get(addr, [])
        gps = gp_refs.get(addr, [])
        if not (ptrs or luis or gps):
            raise ValueError(f"unreferenced EXE string at 0x{addr:08X}: {jp!r}")
        box = _classify_exe_box(addr, ptrs)
        is_data = addr in EXE_DATA_NOTES
        notes = EXE_DATA_NOTES.get(addr, "")
        if addr == 0x800117F8:
            notes = "PS1 memory card icon header title (Shift-JIS)"
        entries.append(
            {
                "id": f"exe_{addr:08X}",
                "addr": f"0x{addr:08X}",
                "section": section,
                "orig_len": len(raw),
                "slot_cap": slot_cap,
                "refs": {
                    "ptr": [f"0x{p:08X}" for p in ptrs],
                    "lui": luis,
                    "gp": gps,
                },
                "box": box,
                "max": 0,
                "jp": jp,
                "en": "",
                "status": "data" if is_data else "todo",
                "notes": notes,
            }
        )

    # 1. Walk .rdata string regions completely (ensuring zero gaps outside jump tables)
    for start_ram, end_ram in EXE_RDATA_TEXT_RANGES:
        cur = start_ram
        while cur < end_ram:
            if _in_jump_table(cur) or exe[ram_to_off(cur)] == 0:
                cur += 1
                continue
            off = ram_to_off(cur)
            nul = exe.find(0, off, ram_to_off(end_ram))
            if nul < 0:
                raise ValueError(f"unterminated .rdata string at 0x{cur:08X}")
            raw = exe[off:nul]
            # Compute padded slot size up to next non-zero byte (or jump table / section end)
            pad_end = nul + 1
            end_off = ram_to_off(end_ram)
            while pad_end < end_off and exe[pad_end] == 0 and not _in_jump_table(off_to_ram(pad_end)):
                pad_end += 1
            add_entry(cur, raw, pad_end - off, "rdata")
            cur = off_to_ram(pad_end)

    # 2. Walk every referenced string entry in .sdata (0x80067CC0..0x80067F64)
    sdata_end = ram_to_off(EXE_SDATA_RANGE[1])
    sdata_addrs = sorted(
        a for a in (set(lui_refs) | set(gp_refs) | set(ptr_refs))
        if EXE_SDATA_RANGE[0] <= a < EXE_SDATA_RANGE[1] and a not in EXE_SDATA_NONSTRING_GLOBALS
    )
    for addr in sdata_addrs:
        off = ram_to_off(addr)
        nul = exe.find(0, off, sdata_end)
        if nul < 0:
            continue
        raw = exe[off:nul]
        if not raw:
            continue
        dec, _ = table.decode(raw, 0, length=len(raw))
        if "[" in dec:
            continue  # binary data global (flags, bitmasks, pointers)
        pad_end = nul + 1
        while pad_end < sdata_end and exe[pad_end] == 0 and off_to_ram(pad_end) not in sdata_addrs:
            pad_end += 1
        add_entry(addr, raw, pad_end - off, "sdata")

    return {"source": "SLPS_005.78", "entries": entries}


def _classify_tak_box(script_idx: int, op: int, win: int | None) -> str:
    if script_idx == 23:
        return "tak_bio"
    if script_idx == 24:
        return "tak_glossary"
    if script_idx in (15, 19):
        return "tak_demo"
    if script_idx in (18, 28):
        return "tak_debug"
    if script_idx == 17:
        if win == 5:
            return "tak_stage_title"
        return "tak_choice" if op in (0x1F, 0x4B) else "tak_prestage"
    # Stage scripts 000..014
    if win == 5:
        return "tak_stage_title"
    if win == 6:
        return "tak_unit_select"
    if op in (0x1F, 0x4B):
        return "tak_choice"
    if win == 1:
        return "tak_objective"
    if win == 2:
        return "tak_center"
    if win == 4:
        return "tak_dialogue_top"
    return "tak_dialogue_bot"


def extract_tak_script(script_idx: int, tak_bytes: bytes, table: tbl_mod.Table) -> dict:
    """Extract all string instructions from one decompressed TAK\\0 script."""
    parsed = tak_mod.parse(tak_bytes)
    # Build offset -> event_id(s) map
    off_to_events: dict[int, list[int]] = {}
    for ev_id, ev_off in enumerate(parsed.entry_offsets):
        if ev_off != 0:
            off_to_events.setdefault(ev_off, []).append(ev_id)

    entries: list[dict] = []
    cur_event: int | None = None
    cur_win: int | None = None
    cur_face: int | None = None

    for ins in parsed.insns:
        if ins.offset in off_to_events:
            cur_event = off_to_events[ins.offset][0]
        if ins.op == 0x00:
            cur_face = None
            continue
        if ins.op == 0x1A and ins.args and not ins.args[0].is_var:
            cur_win = ins.args[0].value
        elif ins.op == 0x31 and len(ins.args) >= 4 and not ins.args[3].is_var:
            cur_face = ins.args[3].value
        elif ins.op in tak_mod.STRING_OPS:
            assert ins.string_bytes is not None and ins.str_offset is not None
            raw = ins.string_bytes
            jp, used = table.decode(raw, 0, length=len(raw))
            if used != len(raw) or table.encode(jp) != raw:
                raise ValueError(f"TAK {script_idx:03d}@0x{ins.offset:04X} roundtrip mismatch")
            header_bytes = ins.str_offset - ins.offset
            max_insn_str_bytes = tak_mod.TAK_MAX_INSN_LEN - header_bytes - 1  # -1 for NUL
            box = _classify_tak_box(script_idx, ins.op, cur_win)
            speaker = FACE_SPEAKERS.get(cur_face, f"face_{cur_face}") if cur_face is not None and box in ("tak_dialogue_bot", "tak_dialogue_top") else ""
            notes_parts = []
            if script_idx in (15, 19):
                notes_parts.append("retail preview/demo script")
            elif script_idx in (18, 28):
                notes_parts.append("developer debug menu script")
            if ins.op in (0x1F, 0x4B):
                notes_parts.append("choice list separated by {nl}")
            entries.append(
                {
                    "id": f"tak{script_idx:03d}_{ins.offset:04X}",
                    "script": script_idx,
                    "offset": f"0x{ins.offset:04X}",
                    "str_offset": f"0x{ins.str_offset:04X}",
                    "op": f"0x{ins.op:02X}",
                    "orig_len": len(raw),
                    "max_bytes": max_insn_str_bytes,
                    "event": cur_event,
                    "win": cur_win,
                    "face": cur_face if box in ("tak_dialogue_bot", "tak_dialogue_top") else None,
                    "speaker": speaker,
                    "box": box,
                    "max": 0,
                    "jp": jp,
                    "en": "",
                    "status": "todo",
                    "notes": "; ".join(notes_parts),
                }
            )

    return {"source": f"TALK/TALK.BPE[{script_idx:03d}]", "script": script_idx, "entries": entries}


def extract_fixed_table(rel: str, raw: bytes, prefix: str, box: str, rec_size: int, table: tbl_mod.Table) -> dict:
    """Extract fixed-length 18-byte NUL-padded name fields from MACH.BIN, PILOT.BIN, or WEAPON.BIN."""
    if len(raw) % rec_size != 0:
        raise ValueError(f"{rel}: size {len(raw)} not divisible by {rec_size}")
    count = len(raw) // rec_size
    entries: list[dict] = []
    for i in range(count):
        rec = raw[i * rec_size : (i + 1) * rec_size]
        field = rec[:18]
        nul = field.find(0)
        if nul < 0:
            raise ValueError(f"{rel}[{i}]: missing NUL in 18-byte name field")
        if any(b != 0 for b in field[nul:]):
            raise ValueError(f"{rel}[{i}]: non-zero byte after NUL in name field")
        name_raw = field[:nul]
        jp, used = table.decode(name_raw, 0, length=len(name_raw))
        if used != len(name_raw) or table.encode(jp) != name_raw:
            raise ValueError(f"{rel}[{i}] roundtrip mismatch")
        is_dummy = name_raw in (b"", b"_")
        entries.append(
            {
                "id": f"{prefix}_{i:02d}",
                "record": i,
                "offset": f"0x{i * rec_size:04X}",
                "orig_len": len(name_raw),
                "max_bytes": 17,
                "box": box,
                "max": 0,
                "jp": jp,
                "en": "",
                "status": "data" if is_dummy else "todo",
                "notes": "dummy/unused record" if is_dummy else "18-byte NUL-padded name field (do not touch bytes 0x12+)",
            }
        )
    return {"source": rel, "record_size": rec_size, "name_field_size": 18, "entries": entries}


def extract_all(tree: Path, table: tbl_mod.Table) -> dict[Path, dict]:
    """Return {relative_path_under_script: doc} for every text source on the disc."""
    out: dict[Path, dict] = {}
    out[Path("exe.json")] = extract_exe((tree / "SLPS_005.78").read_bytes(), table)

    for rel, json_name, prefix, box, rec_size in FIXED_TABLES:
        out[Path(json_name)] = extract_fixed_table(rel, (tree / rel).read_bytes(), prefix, box, rec_size, table)

    talk_entries, _ = bpe.unpack_bpe_archive((tree / "TALK/TALK.BPE").read_bytes())
    for idx, tak_bytes in enumerate(talk_entries):
        if tak_bytes is None:
            continue
        doc = extract_tak_script(idx, tak_bytes, table)
        if doc["entries"]:
            out[Path("talk") / f"tak_{idx:03d}.json"] = doc
    return out


def write_scripts(docs: dict[Path, dict], script_dir: Path, *, force: bool = False) -> tuple[int, int]:
    """Write extracted JSON files without clobbering existing files unless --force is passed."""
    existing = [rel for rel in docs if (script_dir / rel).exists()]
    if existing and not force:
        raise FileExistsError(
            f"{len(existing)} script files already exist (e.g. {existing[0].as_posix()}); pass --force to overwrite"
        )
    total_entries = 0
    for rel, doc in sorted(docs.items()):
        dst = script_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        total_entries += len(doc["entries"])
    return len(docs), total_entries


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract all V-Force text to script/*.json.")
    ap.add_argument("--tree", type=Path, default=None, help="unpacked disc1 tree (default: auto-unpacked work/unpack/disc1/tree)")
    ap.add_argument("--tbl", type=Path, default=ROOT / "tbl/jp.tbl", help="Japanese table file")
    ap.add_argument("--out", type=Path, default=ROOT / "script", help="output script directory")
    ap.add_argument("--force", action="store_true", help="overwrite existing script/*.json files")
    ap.add_argument("--verify", action="store_true", help="verify existing script/*.json against original disc without writing")
    args = ap.parse_args(argv)

    tree = args.tree if args.tree is not None else build.ensure_unpacked(1) / "tree"
    table = tbl_mod.Table.load(args.tbl)
    docs = extract_all(tree, table)

    if args.verify:
        for rel, want_doc in sorted(docs.items()):
            path = args.out / rel
            if not path.is_file():
                raise SystemExit(f"missing extracted file: {path}")
            have_doc = json.loads(path.read_text(encoding="utf-8"))
            have_by_id = {e["id"]: e for e in have_doc["entries"]}
            want_ids = [e["id"] for e in want_doc["entries"]]
            if [e["id"] for e in have_doc["entries"]] != want_ids:
                raise SystemExit(f"{rel}: entry IDs do not match original extraction")
            for w in want_doc["entries"]:
                h = have_by_id[w["id"]]
                if h["jp"] != w["jp"]:
                    raise SystemExit(f"{rel} {w['id']}: jp mismatch")
                if table.encode(h["jp"]) != table.encode(w["jp"]):
                    raise SystemExit(f"{rel} {w['id']}: re-encode mismatch")
        total = sum(len(d["entries"]) for d in docs.values())
        todo = sum(1 for d in docs.values() for e in d["entries"] if e["status"] == "todo")
        data = total - todo
        print(f"extract verify ok: {len(docs)} files, {total} entries ({todo} text, {data} data)")
        return 0

    nfiles, nentries = write_scripts(docs, args.out, force=args.force)
    todo = sum(1 for d in docs.values() for e in d["entries"] if e["status"] == "todo")
    data = nentries - todo
    print(f"extracted {nfiles} files, {nentries} entries ({todo} text, {data} data) -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
