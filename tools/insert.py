"""Insert translated (or marker) text + VWF font + MIPS engine hooks into an unpacked V-Force disc tree.

Handles all 5 text sources (byte-identical across Disc 1, 2, 3):
  - SLPS_005.78 / .79 / .80  (in-place or relocated to 0x801E3000+, ptr & lui/addiu rewrites, romdiff write-log)
  - ETC/FONT8.DAT            (extended binary loaded at boot to 0x801E0000: native 8x8 + VWF12 + VWF8 + MIPS code + relocated EXE strings)
  - TALK/TALK.BPE            (TAK\\0 script rebuild + BPE recompression, limit 0x20000 in expanded Region 2)
  - ETC/MACH.BIN, PILOT.BIN, WEAPON.BIN (18-byte NUL-padded name fields only; bytes 0x12+ untouched)
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

import bpe
import disc as disc_io
import fmv_subs
import font as font_mod
import gfx
import romdiff
import tak as tak_mod
import tbl as tbl_mod

EXE_BASE = 0x80010000
EXE_HDR = 0x800
FONT8_RAM_BASE = 0x801E0000
FMV_SUBS_PTR_OFF = 0x2FFC  # 0x801E2FFC: u32 RAM pointer to compiled SUBS table
RELOC_STR_BASE = 0x801E3000
RELOC_STR_LIMIT = 0x801F8000  # 84 KB max payload (leaves >30 KB stack guard below 0x801FF4B8)
TALK_BPE_EXPANDED_LIMIT = 0x20000
WALL_BPE_EXPANDED_LIMIT = 0x30000
ARMIPS_EXE = ROOT / "tools" / "armips" / "armips.exe"
ASM_FILE = ROOT / "asm" / "vforce_en.asm"

# Verified inline fixed-length lwl/lwr copies in SLPS_005.78 (must keep encoded len <= max_bytes)
INLINE_COPY_MAX: dict[str, int] = {
    "exe_800101BC": 14,
    "exe_800101E8": 30,
    "exe_800117F8": 24,  # PS1 BIOS Shift-JIS save icon title
    "exe_80011828": 14,
    "exe_80011838": 24,
    "exe_80011854": 28,
    "exe_80011874": 26,
    "exe_80011890": 42,
    "exe_800118BC": 24,
    "exe_800118F4": 14,
    "exe_80011904": 81,
    "exe_80011C88": 15,  # patched to strcpy into 16-byte stack buffer 0x68($sp)
    "exe_80011C94": 60,  # sprintf into 80-byte stack buffer 0x18($sp)..0x67($sp) (+15B %s)
}

FIXED_TABLES = (
    ("ETC/MACH.BIN", "mach.json", 44),
    ("ETC/PILOT.BIN", "pilot.json", 32),
    ("ETC/WEAPON.BIN", "weapon.json", 34),
)

DISC_EXE_NAMES = {
    1: "SLPS_005.78",
    2: "SLPS_005.79",
    3: "SLPS_005.80",
}

PRINTF_RE = re.compile(r"#%c|%[-+0-9.]*[dscxX]")
CTRL_PREFIX_RE = re.compile(r"^(?:\{(?:clr|home|c[0-9A-F]|sp8|fw)\})+")
CTRL_SUFFIX_RE = re.compile(r"(?:\{(?:wait|cF|sp8_off|fw_off)\})+$")


def ram_to_off(addr: int) -> int:
    return addr - EXE_BASE + EXE_HDR


def _short_tag(entry_id: str) -> str:
    if entry_id.startswith("exe_800"):
        return f"E{entry_id[7:]}"
    if entry_id.startswith("tak"):
        return f"T{entry_id[3:]}"
    if entry_id.startswith("mach_"):
        return f"M{entry_id[5:]}"
    if entry_id.startswith("pilot_"):
        return f"P{entry_id[6:]}"
    if entry_id.startswith("weapon_"):
        return f"W{entry_id[7:]}"
    return entry_id


def make_marker(entry: dict, table: tbl_mod.Table) -> str:
    """Build a deterministic marker string for Phase 5 box measurement and untranslated-text detection.

    Preserves all printf conversions, choice line counts, leading {clr}, trailing {wait}, and byte limits.
    """
    eid = entry["id"]
    jp = entry["jp"]
    box = entry["box"]

    # PS1 BIOS Memory Card header title must remain Shift-JIS
    if eid == "exe_800117F8":
        return "Ｖ－Ｆｏｒｃｅ　ＭＫＲ"

    tag = _short_tag(eid)

    # Fixed 18-byte (max 17 bytes) name tables: compact marker without '&[' overhead so full ID + word fits
    if box in ("mach_name", "pilot_name", "weapon_name"):
        base = f"[{tag}] Name"
        if len(table.encode(base)) <= 17:
            return base
        return f"{tag} Name"[:17]

    # Choice lists (split on {nl} by 0x8001D188) and multi-option menus
    is_menu_list = (
        box in ("tak_choice", "tak_unit_select")
        or eid in ("exe_80010A0C", "exe_800109E8", "exe_80011C04", "exe_80011C4C", "exe_80011C94", "exe_80011D78", "exe_80011DE0")
        or (box in ("exe_title_menu", "exe_battle_menu", "exe_config_menu", "exe_memcard") and "{nl}" in jp)
    )
    if is_menu_list and "{nl}" in jp:
        jp_lines = jp.split("{nl}")
        out_lines = []
        for idx, line in enumerate(jp_lines):
            specs = PRINTF_RE.findall(line)
            lead_clr = "{clr}" if (idx == 0 and line.startswith("{clr}")) else ""
            tail_wait = "{wait}" if (idx == len(jp_lines) - 1 and line.endswith("{wait}")) else ""
            if specs:
                spec_str = " ".join(specs)
                item = f"{lead_clr}[{tag}.{idx}] {spec_str}{tail_wait}"
            else:
                item = f"{lead_clr}[{tag}.{idx}] Opt{idx}{tail_wait}"
            # Keep color resets clean if line had #%c
            if "#%c" in line:
                item = f"{lead_clr}#%c[{tag}.{idx}]{'{cF}'}{tail_wait}"
            out_lines.append(item)
        res = "{nl}".join(out_lines)
        max_b = INLINE_COPY_MAX.get(eid) or entry.get("max_bytes")
        if max_b is not None and len(table.encode(res)) > max_b:
            compact = []
            for i, l in enumerate(jp_lines):
                if "#%c" in l:
                    compact.append(f"#%c{tag}.{i}{{cF}}")
                elif "%s" in l:
                    compact.append("%s")
                else:
                    sp = PRINTF_RE.findall(l)
                    compact.append(f"{tag}.{i}" + (" " + " ".join(sp) if sp else ""))
            res = "{nl}".join(compact)
        return res

    # Preserve printf format specifiers in exact order
    specs = PRINTF_RE.findall(jp)
    lead_clr = "{clr}" if jp.startswith("{clr}") else ""
    tail_wait = "{wait}" if jp.endswith("{wait}") else ""
    lead_col = ""
    m_col = re.match(r"^(?:\{clr\})?(\{c[0-9A-F]\})", jp)
    if m_col:
        lead_col = m_col.group(1)
    tail_col = "{cF}" if jp.endswith("{cF}") else ""

    if specs:
        spec_join = " ".join(specs)
        cand = f"{lead_clr}{lead_col}[{tag}] {spec_join}{tail_col}{tail_wait}"
        max_b = INLINE_COPY_MAX.get(eid) or entry.get("max_bytes")
        if max_b is not None and len(table.encode(cand)) > max_b:
            cand = f"{lead_clr}{lead_col}{tag} {spec_join}{tail_col}{tail_wait}"
        return cand

    # Inline-copied short EXE strings (memory card / CD errors / #AAttack#F)
    if eid in INLINE_COPY_MAX:
        cap = INLINE_COPY_MAX[eid]
        # Note: '[' and ']' take 2 bytes each via '&['/'&]', so keep compact if cap <= 15
        for cand in (
            f"{lead_clr}{lead_col}[{tag}] Marker{tail_col}{tail_wait}",
            f"{lead_clr}{lead_col}[{tag}]{tail_col}{tail_wait}",
            f"{lead_clr}{lead_col}{tag}{tail_col}{tail_wait}",
        ):
            if len(table.encode(cand)) <= cap:
                return cand
        raise ValueError(f"cannot fit marker for {eid} in {cap} bytes")

    # Box-specific sample widths to visibly probe boxes during Phase 5
    if box in ("tak_dialogue_bot", "tak_dialogue_top", "tak_bio", "tak_glossary", "tak_objective", "tak_demo"):
        sample = f"{lead_clr}[{tag}] The quick brown fox jumps over the lazy dog, 0123456789!{tail_wait}"
    elif box in ("tak_center", "tak_prestage", "tak_stage_title", "tak_debug"):
        sample = f"{lead_clr}[{tag}] Quick brown fox, 0123!{tail_wait}"
    elif box in ("exe_option_desc", "exe_movie_list", "exe_bgm_list", "exe_bio_list", "exe_glossary_list", "exe_stage_title"):
        sample = f"{lead_clr}[{tag}] Quick brown fox{tail_wait}"
    elif box in ("exe_terrain", "exe_altitude", "exe_stage_region", "exe_faction", "exe_option_name"):
        sample = f"[{tag}]"
    else:
        sample = f"{lead_clr}{lead_col}[{tag}] Test{tail_col}{tail_wait}"

    max_b = entry.get("max_bytes")
    if max_b is not None and len(table.encode(sample)) > max_b:
        sample = f"{lead_clr}[{tag}] Ok{tail_wait}"
    return sample


def _put(buf: bytearray, off: int, data: bytes, by: str, orig: bytes, log: list[str]) -> None:
    """Single write helper for SLPS_005.78 that records every change for romdiff --writes verification."""
    orig_slice = orig[off : off + len(data)]
    if len(orig_slice) < len(data):
        orig_slice = orig_slice.ljust(len(data), b"\xff")
    log.append(f"{off:X} {orig_slice.hex()} {data.hex()} {by}")
    buf[off : off + len(data)] = data


def _rewrite_lui_use(
    exe_buf: bytearray,
    orig_exe: bytes,
    log: list[str],
    entry_id: str,
    orig_addr: int,
    new_addr: int,
    ref: dict,
) -> None:
    """Verify original MIPS lui+addiu/ori pair resolves to orig_addr, then rewrite it to new_addr."""
    lui_pc = int(ref["lui"], 16)
    use_pc = int(ref["use"], 16)
    op_name = ref["op"]
    if op_name != "addiu":
        raise ValueError(f"{entry_id}: cannot relocate non-addiu lui ref {op_name} at {ref['use']}")

    lui_off = ram_to_off(lui_pc)
    use_off = ram_to_off(use_pc)
    lui_insn = struct.unpack_from("<I", orig_exe, lui_off)[0]
    use_insn = struct.unpack_from("<I", orig_exe, use_off)[0]

    # Verify original instruction pair decodes to orig_addr
    if (lui_insn >> 26) != 0x0F or (use_insn >> 26) != 0x09:
        raise ValueError(f"{entry_id}: unexpected opcodes at {ref['lui']}/{ref['use']}")
    hi_old = (lui_insn & 0xFFFF) << 16
    lo_old = use_insn & 0xFFFF
    simm_old = lo_old - 0x10000 if lo_old >= 0x8000 else lo_old
    got = (hi_old + simm_old) & 0xFFFFFFFF
    if got != orig_addr:
        raise ValueError(f"{entry_id}: lui+addiu at {ref['lui']}/{ref['use']} resolves to 0x{got:08X}, expected 0x{orig_addr:08X}")

    lo_new = new_addr & 0xFFFF
    hi_new = ((new_addr >> 16) + (1 if lo_new >= 0x8000 else 0)) & 0xFFFF
    new_lui = (lui_insn & 0xFFFF0000) | hi_new
    new_use = (use_insn & 0xFFFF0000) | lo_new

    _put(exe_buf, lui_off, struct.pack("<I", new_lui), f"lui:{entry_id}", orig_exe, log)
    _put(exe_buf, use_off, struct.pack("<I", new_use), f"addiu:{entry_id}", orig_exe, log)


def _assemble_asm(exe_buf: bytearray, font8_buf: bytearray, orig_exe: bytes, log: list[str]) -> None:
    """Assemble asm/vforce_en.asm with armips -erroronwarning into exe_buf and font8_buf, logging every EXE write."""
    if not ARMIPS_EXE.is_file():
        raise FileNotFoundError(f"armips not found at {ARMIPS_EXE}")
    with tempfile.TemporaryDirectory(prefix="vforce_asm_") as td:
        td_path = Path(td)
        tmp_exe = td_path / "exe.bin"
        tmp_f8 = td_path / "font8.bin"
        tmp_exe.write_bytes(exe_buf)
        tmp_f8.write_bytes(font8_buf)
        res = subprocess.run(
            [
                str(ARMIPS_EXE),
                str(ASM_FILE),
                "-erroronwarning",
                "-strequ",
                "EXE_FILE",
                str(tmp_exe),
                "-strequ",
                "FONT8_FILE",
                str(tmp_f8),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"armips failed (rc={res.returncode}):\n{res.stdout}\n{res.stderr}")
        patched_exe = tmp_exe.read_bytes()
        patched_f8 = tmp_f8.read_bytes()

    # Log every contiguous modified span from armips into romdiff write log
    i = 0
    n = len(exe_buf)
    while i < n:
        if patched_exe[i] != exe_buf[i]:
            j = i
            while j < n and patched_exe[j] != exe_buf[j]:
                j += 1
            _put(exe_buf, i, patched_exe[i:j], f"asm:0x{i - EXE_HDR + EXE_BASE:08X}", orig_exe, log)
            i = j
        else:
            i += 1
    font8_buf[:] = patched_f8


def _resolve_text(entry: dict, lang: str, marker: bool, overrides: dict[str, str], table: tbl_mod.Table) -> str | None:
    """Return text to insert for entry, or None to keep original bytes untouched."""
    eid = entry["id"]
    if eid in overrides:
        return overrides[eid]
    if entry.get("status") == "data":
        return None
    if marker:
        return make_marker(entry, table)
    val = entry.get(lang, "")
    return val if val else None


def patch_tree(
    stage_dir: Path,
    disc: int,
    lang: str = "en",
    *,
    marker: bool = False,
    overrides: dict[str, str] | None = None,
    script_dir: Path | None = None,
    tbl_path: Path | None = None,
    writes_out: Path | None = None,
    slots_out: Path | None = None,
    strings_out: Path | None = None,
    tak_meta_out: Path | None = None,
) -> dict:
    """Patch all text, VWF fonts, and MIPS engine hooks inside a staged disc directory (stage_dir/tree/).

    Returns a stats dict and asserts romdiff --writes passes with 0 errors on the EXE.
    """
    tree = stage_dir / "tree"
    sdir = script_dir or (ROOT / "script")
    tpath = tbl_path or (ROOT / "tbl" / f"{lang}.tbl")
    table = tbl_mod.Table.load(tpath)
    ov = overrides or {}

    exe_name = DISC_EXE_NAMES[disc]
    exe_path = tree / exe_name
    orig_exe = exe_path.read_bytes()
    exe_buf = bytearray(orig_exe)
    writes_log: list[str] = []

    # 1. Prepare extended ETC/FONT8.DAT layout (0x3000 header/fonts/code + relocated strings)
    orig_font8 = (tree / "ETC" / "FONT8.DAT").read_bytes()
    font8_buf = bytearray(RELOC_STR_BASE - FONT8_RAM_BASE)
    font8_buf[0x0000:0x0800] = font_mod.patch_font8_base(orig_font8)
    w12, b12, _ = font_mod.build_vwf12_tables()
    w8, b8, _ = font_mod.build_vwf8_tables()
    font8_buf[0x0800:0x0900] = w12
    font8_buf[0x0900:0x1100] = b12
    font8_buf[0x1100:0x1200] = w8
    font8_buf[0x1200:0x1600] = b8

    # 2. Assemble MIPS VWF engine & hooks into exe_buf and font8_buf[0x1600..0x2FFF]
    _assemble_asm(exe_buf, font8_buf, orig_exe, writes_log)

    # 3. Insert EXE strings (in-place when fitting slot_cap, else relocate to 0x801E3000+)
    exe_doc = json.loads((sdir / "exe.json").read_text(encoding="utf-8"))
    reloc_pool = bytearray()
    exe_written = 0
    exe_relocated = 0
    slot_addrs: list[tuple[int, str]] = []  # (ram_addr, id) for jp_left --slots verification

    for entry in exe_doc["entries"]:
        text = _resolve_text(entry, lang, marker, ov, table)
        if text is None:
            continue
        eid = entry["id"]
        addr = int(entry["addr"], 16)
        slot_cap = int(entry["slot_cap"])
        encoded = table.encode(text)
        if b"\x00" in encoded:
            raise ValueError(f"{eid}: embedded NUL byte in encoded text")

        if eid in INLINE_COPY_MAX and len(encoded) > INLINE_COPY_MAX[eid]:
            raise ValueError(f"{eid}: encoded {len(encoded)} B exceeds inline-copy limit {INLINE_COPY_MAX[eid]} B")

        if len(encoded) + 1 <= slot_cap:
            # Fits in-place: write string + NUL + zero-pad old bytes so no stale Japanese remains
            off = ram_to_off(addr)
            padded = encoded + b"\x00" * (slot_cap - len(encoded))
            _put(exe_buf, off, padded, f"str:{eid}", orig_exe, writes_log)
            slot_addrs.append((addr, eid))
        else:
            if eid in INLINE_COPY_MAX and eid not in ("exe_80011C88", "exe_80011C94"):
                raise ValueError(f"{eid}: inline-copied string cannot be relocated (len={len(encoded)}, cap={slot_cap})")
            if entry["refs"]["gp"]:
                raise ValueError(f"{eid}: cannot relocate $gp-referenced string")
            # Align relocated string to 4 bytes in 0x801E3000+ pool
            while len(reloc_pool) & 3:
                reloc_pool.append(0)
            new_addr = RELOC_STR_BASE + len(reloc_pool)
            reloc_pool.extend(encoded)
            reloc_pool.append(0)
            if RELOC_STR_BASE + len(reloc_pool) > RELOC_STR_LIMIT:
                raise ValueError(f"relocated EXE string pool overflowed 0x{RELOC_STR_LIMIT:08X}")

            # Zero-out vacated original slot in EXE so jp_left.py never sees orphaned Japanese
            off = ram_to_off(addr)
            _put(exe_buf, off, b"\x00" * slot_cap, f"vacate:{eid}", orig_exe, writes_log)

            # Verify and rewrite every 32-bit pointer-table slot
            for ptr_hex in entry["refs"]["ptr"]:
                ptr_ram = int(ptr_hex, 16)
                ptr_off = ram_to_off(ptr_ram)
                orig_val = struct.unpack_from("<I", orig_exe, ptr_off)[0]
                if orig_val != addr:
                    raise ValueError(f"{eid}: ptr slot {ptr_hex} holds 0x{orig_val:08X}, expected 0x{addr:08X}")
                _put(exe_buf, ptr_off, struct.pack("<I", new_addr), f"ptr:{eid}@{ptr_hex}", orig_exe, writes_log)

            # Verify and rewrite every lui+addiu pair
            for lref in entry["refs"]["lui"]:
                _rewrite_lui_use(exe_buf, orig_exe, writes_log, eid, addr, new_addr, lref)

            slot_addrs.append((new_addr, eid))
            exe_relocated += 1
        exe_written += 1

    # Verify every single changed byte in SLPS_005.XX via romdiff write-log check!
    parsed_writes = []
    for line in writes_log:
        parts = line.split(None, 3)
        parsed_writes.append((int(parts[0], 16), bytes.fromhex(parts[1]), bytes.fromhex(parts[2]), parts[3]))
    errs, ok_bytes = romdiff.check(orig_exe, bytes(exe_buf), [], parsed_writes)
    if errs:
        raise RuntimeError("EXE romdiff verification failed:\n" + "\n".join(errs[:20]))

    if writes_out is not None:
        writes_out.parent.mkdir(parents=True, exist_ok=True)
        writes_out.write_text("\n".join(writes_log) + "\n", encoding="utf-8", newline="\n")
    if slots_out is not None:
        slots_out.parent.mkdir(parents=True, exist_ok=True)
        slots_out.write_text(
            "\n".join(f"0x{a:08X}\t{eid}" for a, eid in slot_addrs) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    # Finalize extended ETC/FONT8.DAT: relocated EXE strings + compiled FMV subtitle table (padded to 0x800)
    font8_buf.extend(reloc_pool)
    fmv_sub_stats = {"movies": 0, "cards": 0, "lines": 0, "bytes": 0}
    if not marker and (sdir / "fmv").is_dir():
        while len(font8_buf) & 3:
            font8_buf.append(0)
        fmv_ram_addr = FONT8_RAM_BASE + len(font8_buf)
        fmv_blob, fmv_sub_stats = fmv_subs.pack_table(sdir / "fmv")
        struct.pack_into("<I", font8_buf, FMV_SUBS_PTR_OFF, fmv_ram_addr)
        font8_buf.extend(fmv_blob)
    else:
        struct.pack_into("<I", font8_buf, FMV_SUBS_PTR_OFF, 0)

    pad = (-len(font8_buf)) % 0x800
    if pad:
        font8_buf.extend(b"\x00" * pad)
    if FONT8_RAM_BASE + len(font8_buf) > RELOC_STR_LIMIT:
        raise ValueError(f"extended FONT8.DAT size 0x{len(font8_buf):X} exceeds free RAM limit 0x{RELOC_STR_LIMIT:08X}")

    disc_io.write_staged_file(stage_dir, exe_name, bytes(exe_buf))
    disc_io.write_staged_file(stage_dir, "ETC/FONT8.DAT", bytes(font8_buf))

    # 4. Insert fixed-length 18-byte name tables (MACH.BIN, PILOT.BIN, WEAPON.BIN)
    fixed_written = 0
    string_rows: list[tuple[str, int]] = [(eid, addr) for addr, eid in slot_addrs]
    fixed_bases = {"ETC/MACH.BIN": 0x02000000, "ETC/PILOT.BIN": 0x03000000, "ETC/WEAPON.BIN": 0x04000000}
    for rel_path, json_name, rec_size in FIXED_TABLES:
        fpath = tree / rel_path
        orig_tbl = fpath.read_bytes()
        out_tbl = bytearray(orig_tbl)
        doc = json.loads((sdir / json_name).read_text(encoding="utf-8"))
        base_id = fixed_bases[rel_path]
        for entry in doc["entries"]:
            text = _resolve_text(entry, lang, marker, ov, table)
            if text is None:
                continue
            encoded = table.encode(text)
            if len(encoded) > 17:
                raise ValueError(f"{entry['id']}: encoded {len(encoded)} B exceeds 17-byte name field")
            if b"\x00" in encoded:
                raise ValueError(f"{entry['id']}: embedded NUL byte")
            rec = int(entry["record"])
            rec_off = rec * rec_size
            out_tbl[rec_off : rec_off + 18] = encoded + b"\x00" * (18 - len(encoded))
            string_rows.append((entry["id"], base_id | rec))
            fixed_written += 1
        # Assert stat/flag bytes 0x12..rec_size-1 are 100% untouched
        for r in range(len(orig_tbl) // rec_size):
            a = r * rec_size + 18
            b = (r + 1) * rec_size
            if out_tbl[a:b] != orig_tbl[a:b]:
                raise RuntimeError(f"{rel_path} record {r}: stat bytes modified!")
        disc_io.write_staged_file(stage_dir, rel_path, bytes(out_tbl))

    # 5. Insert TALK/TALK.BPE (TAK\0 scripts)
    talk_path = tree / "TALK" / "TALK.BPE"
    orig_talk_bpe = talk_path.read_bytes()
    dec_entries, _ = bpe.unpack_bpe_archive(orig_talk_bpe)
    replacements: dict[int, bytes] = {}
    tak_written = 0
    tak_str_meta: dict[int, list[tuple[int, int]]] = {}  # script_idx -> [(rebuilt_str_off, hex_id)]

    for jpath in sorted((sdir / "talk").glob("tak_*.json")):
        doc = json.loads(jpath.read_text(encoding="utf-8"))
        idx = int(doc["script"])
        str_overrides: dict[int, bytes] = {}
        orig_entries_by_off: dict[int, str] = {}
        for entry in doc["entries"]:
            text = _resolve_text(entry, lang, marker, ov, table)
            if text is None:
                continue
            encoded = table.encode(text)
            insn_off = int(entry["offset"], 16)
            str_overrides[insn_off] = encoded
            orig_entries_by_off[insn_off] = entry["id"]
            tak_written += 1
        if str_overrides:
            orig_tak = dec_entries[idx]
            assert orig_tak is not None
            parsed = tak_mod.parse(orig_tak)
            rebuilt_tak = tak_mod.rebuild(parsed, str_overrides)
            replacements[idx] = rebuilt_tak
            rebuilt_parsed = tak_mod.parse(rebuilt_tak)
            orig_sins = parsed.string_insns()
            new_sins = rebuilt_parsed.string_insns()
            meta_list: list[tuple[int, int]] = []
            for s_idx, (oins, nins) in enumerate(zip(orig_sins, new_sins)):
                eid = orig_entries_by_off.get(oins.offset)
                if eid is not None:
                    hid = 0x01000000 | (idx << 12) | s_idx
                    string_rows.append((eid, hid))
                    assert nins.str_offset is not None
                    meta_list.append((nins.str_offset, hid))
            tak_str_meta[idx] = meta_list

    if strings_out is not None:
        strings_out.parent.mkdir(parents=True, exist_ok=True)
        strings_out.write_text(
            "# id\thex_id\n" + "\n".join(f"{eid}\t{hid:08X}" for eid, hid in string_rows) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    if tak_meta_out is not None:
        tak_meta_out.parent.mkdir(parents=True, exist_ok=True)
        lines = ["return {"]
        lines.append("  exe = {")
        for addr, _eid in slot_addrs:
            lines.append(f"    [0x{addr:08X}] = true,")
        lines.append("  },")
        lines.append("  tak = {")
        for sc_idx in sorted(tak_str_meta):
            entries_s = ", ".join(f"[{off}] = 0x{hid:08X}" for off, hid in tak_str_meta[sc_idx])
            lines.append(f"    [{sc_idx}] = {{ {entries_s} }},")
        lines.append("  },")
        lines.append("}")
        tak_meta_out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    if replacements:
        new_talk_bpe = bpe.patch_bpe_archive(orig_talk_bpe, replacements, limit=TALK_BPE_EXPANDED_LIMIT)
        disc_io.write_staged_file(stage_dir, "TALK/TALK.BPE", new_talk_bpe)
        talk_bpe_size = len(new_talk_bpe)
    else:
        talk_bpe_size = len(orig_talk_bpe)

    # 6. Redrawn graphics text (the marker build keeps the Japanese: it shows what is not a string)
    if not marker:
        for rel_path, data in gfx.build(tree)[0].items():
            if len(data) > (tree / rel_path).stat().st_size:
                raise ValueError(f"{rel_path}: {len(data)} B is larger than the original the game's buffer was sized for")
            disc_io.write_staged_file(stage_dir, rel_path, data)

    return {
        "exe_written": exe_written,
        "exe_relocated": exe_relocated,
        "exe_romdiff_bytes": ok_bytes,
        "font8_size": len(font8_buf),
        "fixed_written": fixed_written,
        "tak_written": tak_written,
        "tak_scripts_rebuilt": len(replacements),
        "talk_bpe_size": talk_bpe_size,
        "fmv_movies": fmv_sub_stats["movies"],
        "fmv_cards": fmv_sub_stats["cards"],
        "fmv_bytes": fmv_sub_stats["bytes"],
    }
