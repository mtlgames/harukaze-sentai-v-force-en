"""Save editor for Harukaze Sentai V-Force (PS1 memory card .mcd, BISLPS-00578V-FORCE).

Always edits from a real game-written base memory card (work/saves/base.mcd), never zeros.
If work/saves/base.mcd is absent on a fresh clone, --make-cases generates it in-game first.
Fixes global, per-slot, and suspend block u16 checksums (verified against 0x8002CB00 / 0x8002CF60).

Usage:
    python -X utf8 tools/debug/save.py --inspect FILE.mcd
    python -X utf8 tools/debug/save.py --in work/saves/base.mcd --out edited.mcd --slot 1 --stage 4 --pilot-levels 99 --max-stage 16
    python -X utf8 tools/debug/save.py --make-cases work/saves
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE = ROOT / "work" / "saves" / "base.mcd"

MCD_SIZE = 0x20000
SAVE_NAME = b"BISLPS-00578V-FORCE"
GLOBAL_OFF = 0x200
GLOBAL_LEN = 0x7E
GLOBAL_CSUM_OFF = 0x27E
SLOTS_OFF = 0x280
SLOT_STRIDE = 0x180
SLOT_DATA_LEN = 0x17E
SLOT_CSUM_REL = 0x17E
SLOT_STAGE_REL = 0x15E
NUM_SLOTS = 10  # 0 = suspend, 1..9 = FILE 1..FILE 9
SUSPEND_OFF = 0x1180
SUSPEND_LEN = 0xAF8
SUSPEND_CSUM_OFF = 0x1C78


def sum16(buf: bytes) -> int:
    """Exact Harukaze Sentai V-Force save checksum (0x8002CB30 / 0x8002CF60)."""
    prev = 1
    total = 0
    for b in buf:
        total = (total + prev * b) & 0xFFFFFFFF
        prev = b
    return total & 0xFFFF


def find_save_block(mcd: bytes) -> int:
    """Return byte offset (0x2000 * block) of BISLPS-00578V-FORCE in the 128 KB memory card."""
    if len(mcd) != MCD_SIZE:
        raise ValueError(f"expected {MCD_SIZE}-byte PS1 .mcd, got {len(mcd)}")
    for slot in range(15):
        hdr = mcd[(slot + 1) * 128 : (slot + 2) * 128]
        if hdr[0] == 0x51 and hdr[10 : 10 + len(SAVE_NAME)] == SAVE_NAME:
            return (slot + 1) * 0x2000
    raise ValueError(f"{SAVE_NAME.decode()} not found in memory card directory")


class VForceSave:
    def __init__(self, mcd_bytes: bytes):
        self.data = bytearray(mcd_bytes)
        self.blk_off = find_save_block(mcd_bytes)

    @classmethod
    def load(cls, path: str | Path) -> "VForceSave":
        return cls(Path(path).read_bytes())

    def _slot_off(self, slot: int) -> int:
        if not (0 <= slot < NUM_SLOTS):
            raise ValueError(f"slot {slot} out of range 0..9")
        return self.blk_off + SLOTS_OFF + slot * SLOT_STRIDE

    def get_max_stage(self) -> int:
        return struct.unpack_from("<H", self.data, self.blk_off + GLOBAL_OFF + 0x22)[0]

    def set_max_stage(self, val: int) -> None:
        struct.pack_into("<H", self.data, self.blk_off + GLOBAL_OFF + 0x22, val & 0xFFFF)

    def set_global_flag(self, flag_id: int, on: bool) -> None:
        if flag_id < 0x200 or flag_id >= 0x300:
            raise ValueError(f"global flag 0x{flag_id:x} out of range 0x200..0x2FF")
        r = flag_id - 0x200
        idx = self.blk_off + GLOBAL_OFF + (r >> 3)
        mask = 0x80 >> (r & 7)
        if on:
            self.data[idx] |= mask
        else:
            self.data[idx] &= ~mask

    def copy_slot(self, src_slot: int, dst_slot: int) -> None:
        s = self._slot_off(src_slot)
        d = self._slot_off(dst_slot)
        self.data[d : d + SLOT_STRIDE] = self.data[s : s + SLOT_STRIDE]

    def get_stage(self, slot: int) -> int:
        return self.data[self._slot_off(slot) + SLOT_STAGE_REL]

    def set_stage(self, slot: int, stage: int) -> None:
        if not (1 <= stage <= 15):
            raise ValueError(f"stage {stage} out of range 1..15")
        self.data[self._slot_off(slot) + SLOT_STAGE_REL] = stage

    def set_flag(self, slot: int, flag_id: int, on: bool) -> None:
        if flag_id >= 0x200:
            self.set_global_flag(flag_id, on)
            return
        idx = self._slot_off(slot) + (flag_id >> 3)
        mask = 0x80 >> (flag_id & 7)
        if on:
            self.data[idx] |= mask
        else:
            self.data[idx] &= ~mask

    def set_var(self, slot: int, var_id: int, val: int) -> None:
        if var_id >= 0x80:
            off = self.blk_off + GLOBAL_OFF + 0x20 + (var_id - 0x80) * 2
            struct.pack_into("<H", self.data, off, val & 0xFFFF)
            return
        off = self._slot_off(slot) + 0x40 + var_id * 2
        struct.pack_into("<H", self.data, off, val & 0xFFFF)

    def get_var(self, slot: int, var_id: int) -> int:
        if var_id >= 0x80:
            off = self.blk_off + GLOBAL_OFF + 0x20 + (var_id - 0x80) * 2
            return struct.unpack_from("<H", self.data, off)[0]
        off = self._slot_off(slot) + 0x40 + var_id * 2
        return struct.unpack_from("<H", self.data, off)[0]

    def set_pilot_levels(self, slot: int, level: int) -> None:
        for i in range(14):
            self.set_var(slot, 0x44 + i, level)

    def set_pilot_kills(self, slot: int, kills: int) -> None:
        for i in range(14):
            self.set_var(slot, 0x52 + i, kills)

    def fix_checksums(self) -> None:
        b = self.blk_off
        g = sum16(bytes(self.data[b + GLOBAL_OFF : b + GLOBAL_OFF + GLOBAL_LEN]))
        struct.pack_into("<H", self.data, b + GLOBAL_CSUM_OFF, g)
        for slot in range(NUM_SLOTS):
            off = self._slot_off(slot)
            if self.data[off + SLOT_STAGE_REL] != 0:
                c = sum16(bytes(self.data[off : off + SLOT_DATA_LEN]))
                struct.pack_into("<H", self.data, off + SLOT_CSUM_REL, c)
        if self.data[self._slot_off(0) + SLOT_STAGE_REL] != 0:
            s = sum16(bytes(self.data[b + SUSPEND_OFF : b + SUSPEND_OFF + SUSPEND_LEN]))
            struct.pack_into("<H", self.data, b + SUSPEND_CSUM_OFF, s)
        # Recompute PS1 memory card directory frame XORs (frames 0..15)
        for frame in range(16):
            f_off = frame * 128
            xor = 0
            for x in self.data[f_off : f_off + 127]:
                xor ^= x
            self.data[f_off + 127] = xor

    def verify_checksums(self) -> list[str]:
        errs = []
        b = self.blk_off
        g_calc = sum16(bytes(self.data[b + GLOBAL_OFF : b + GLOBAL_OFF + GLOBAL_LEN]))
        g_got = struct.unpack_from("<H", self.data, b + GLOBAL_CSUM_OFF)[0]
        if g_calc != g_got:
            errs.append(f"global checksum mismatch: calc=0x{g_calc:04x} got=0x{g_got:04x}")
        for slot in range(NUM_SLOTS):
            off = self._slot_off(slot)
            stg = self.data[off + SLOT_STAGE_REL]
            if stg != 0:
                calc = sum16(bytes(self.data[off : off + SLOT_DATA_LEN]))
                got = struct.unpack_from("<H", self.data, off + SLOT_CSUM_REL)[0]
                if calc != got:
                    errs.append(f"slot {slot} (stage {stg}) checksum mismatch: calc=0x{calc:04x} got=0x{got:04x}")
        return errs

    def save(self, path: str | Path) -> None:
        self.fix_checksums()
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self.data)


def inspect_file(path: str | Path) -> int:
    sv = VForceSave.load(path)
    errs = sv.verify_checksums()
    print(f"{path}: block_off=0x{sv.blk_off:x} var81(max_stage)={sv.get_max_stage()} errs={len(errs)}")
    for slot in range(NUM_SLOTS):
        stg = sv.get_stage(slot)
        if stg:
            lv0 = sv.get_var(slot, 0x44)
            k0 = sv.get_var(slot, 0x52)
            label = "SUSPEND" if slot == 0 else f"FILE {slot}"
            print(f"  {label:7s}: stage={stg:2d} pilot0_lv={lv0} pilot0_kills={k0}")
    for e in errs:
        print("  ERROR:", e)
    return 1 if errs else 0


def ensure_base_save(base_path: Path, rom: Path | None = None) -> Path:
    """Ensure a real game-written base .mcd exists (captures one in-game via emu.py if missing)."""
    if base_path.exists():
        return base_path
    sys.path.insert(0, str(ROOT / "tools"))
    from skill import SKILL
    rom_path = rom or (ROOT / "build" / "vforce_en_disc1.cue")
    run_dir = ROOT / "work" / "qa" / "_make_base_save"
    r = subprocess.run([
        sys.executable, "-X", "utf8", str(Path(SKILL) / "scripts" / "emu.py"),
        str(rom_path), "--out", str(run_dir),
        "--script", str(ROOT / "tools" / "debug" / "warp.lua"),
        "--script", str(ROOT / "tools" / "debug" / "make_base_save.lua"),
        "--var", "SCENE='data_save'", "--frames", "5500", "--smoke",
    ])
    if r.returncode != 0:
        raise RuntimeError(f"failed to capture base save in-game (emu.py exit {r.returncode})")
    base_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(run_dir / "memcard1.mcd", base_path)
    return base_path


def make_cases(base_path: Path, out_dir: Path) -> None:
    """Generate deterministic edited save fixtures for scene_states.py --sav-cases and stress testing."""
    ensure_base_save(base_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Case 1: Stage 1 edited save (verifies lowering stage + flag 0x64 + checksum fix)
    s1 = VForceSave.load(base_path)
    s1.set_stage(1, 1)
    s1.set_flag(1, 0x64, True)
    s1.set_max_stage(16)
    s1.save(out_dir / "case_stage01.mcd")

    # Case 2: Stage 4 maxed-stats save (max pilot levels 99, max kills 999, all options unlocked)
    s2 = VForceSave.load(base_path)
    s2.set_stage(1, 4)
    s2.set_flag(1, 0x64, True)
    s2.set_pilot_levels(1, 99)
    s2.set_pilot_kills(1, 999)
    s2.set_max_stage(16)
    s2.save(out_dir / "case_stage04_max.mcd")

    # Case 3: All 9 save slots populated across all 3 pages (Slot 1 = Stage 3; stress tests Load/Save UI)
    s3 = VForceSave.load(base_path)
    stages = [3, 1, 2, 4, 5, 6, 10, 12, 15]
    for idx, stg in enumerate(stages, start=1):
        if idx > 1:
            s3.copy_slot(1, idx)
        s3.set_stage(idx, stg)
        s3.set_flag(idx, 0x64, True)
        s3.set_pilot_levels(idx, min(99, stg * 6))
    s3.set_max_stage(16)
    s3.save(out_dir / "case_all9slots.mcd")
    print(f"wrote 3 edited save cases to {out_dir}")


def make_stress_saves(base_path: Path, out_dir: Path) -> None:
    """Generate Phase 8 stress saves (work/saves/stress_*.mcd):
    - stress_all9slots.mcd : all 9 slots populated across all 3 pages with widest stage titles & regions
    - stress_maxstats.mcd  : Stage 4 mid-game, all 14 pilots Lv 99, 999 kills, all options unlocked
    - stress_minstats.mcd  : Stage 1 start, all 14 pilots Lv 1, 0 kills (tests 0/1 numbers)
    - stress_late_stage.mcd: Stage 14 (widest unit/pilot/weapon names: Reliable View, Commander Murao, etc.)
    """
    ensure_base_save(base_path)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. All 9 slots populated with widest stage titles & regions (Fortress / Baskiel Empire Attacks! / Emperor Moralei Oyster)
    s_all = VForceSave.load(base_path)
    stages = [15, 1, 14, 4, 13, 11, 5, 10, 12]
    for idx, stg in enumerate(stages, start=1):
        if idx > 1:
            s_all.copy_slot(1, idx)
        s_all.set_stage(idx, stg)
        s_all.set_flag(idx, 0x64, True)
        s_all.set_pilot_levels(idx, 99 if idx == 1 else min(99, stg * 6))
        s_all.set_pilot_kills(idx, 999 if idx == 1 else stg * 10)
    s_all.set_max_stage(16)
    s_all.save(out_dir / "stress_all9slots.mcd")

    # 2. Max stats (Lv 99, 999 kills) at Stage 4
    s_max = VForceSave.load(base_path)
    s_max.set_stage(1, 4)
    s_max.set_flag(1, 0x64, True)
    s_max.set_pilot_levels(1, 99)
    s_max.set_pilot_kills(1, 999)
    s_max.set_max_stage(16)
    s_max.save(out_dir / "stress_maxstats.mcd")

    # 3. Min stats (Lv 1, 0 kills) at Stage 1
    s_min = VForceSave.load(base_path)
    s_min.set_stage(1, 1)
    s_min.set_flag(1, 0x64, True)
    s_min.set_pilot_levels(1, 1)
    s_min.set_pilot_kills(1, 0)
    s_min.set_max_stage(16)
    s_min.save(out_dir / "stress_minstats.mcd")

    # 4. Late stage (Stage 14) with maxed pilots (Lv 99, EXP 99) for widest late-game mechs/pilots/weapons
    s_late = VForceSave.load(base_path)
    s_late.set_stage(1, 14)
    s_late.set_flag(1, 0x64, True)
    s_late.set_pilot_levels(1, 99)
    s_late.set_pilot_kills(1, 99)
    s_late.set_max_stage(16)
    s_late.save(out_dir / "stress_late_stage.mcd")

    # 5. Remaining 6 stages (2, 3, 6, 7, 8, 9 - including Moon region) so all 15 stage titles & all 4 regions render
    s_oth = VForceSave.load(base_path)
    for idx, stg in enumerate([2, 3, 6, 7, 8, 9], start=1):
        if idx > 1:
            s_oth.copy_slot(1, idx)
        s_oth.set_stage(idx, stg)
        s_oth.set_flag(idx, 0x64, True)
        s_oth.set_pilot_levels(idx, stg * 5)
    s_oth.set_max_stage(16)
    s_oth.save(out_dir / "stress_stages_other.mcd")

    # 6. Unformatted blank 128 KB card (tests real PS1 unformatted-card & format prompts)
    (out_dir / "stress_unformatted.mcd").write_bytes(b"\x00" * MCD_SIZE)
    print(f"wrote 6 stress saves to {out_dir}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inspect", help="inspect a .mcd save file and verify checksums")
    ap.add_argument("--make-cases", help="generate standard edited .mcd test cases in DIR")
    ap.add_argument("--make-stress", help="generate Phase 8 stress .mcd saves in DIR")
    ap.add_argument("--in", dest="src", default=str(DEFAULT_BASE), help="base game-written .mcd")
    ap.add_argument("--out", dest="dst", help="output .mcd path")
    ap.add_argument("--slot", type=int, default=1, help="target save slot 1..9 (default 1)")
    ap.add_argument("--copy-from", type=int, help="copy base data from slot N before editing")
    ap.add_argument("--stage", type=int, help="set stage number 1..15")
    ap.add_argument("--max-stage", type=int, help="set global var 0x81 (Options unlocks; 16 = all)")
    ap.add_argument("--pilot-levels", type=int, help="set all 14 pilots' levels")
    ap.add_argument("--pilot-kills", type=int, help="set all 14 pilots' kill counts")
    ap.add_argument("--flag", action="append", default=[], help="set flag HEX=0|1 (repeatable)")
    ap.add_argument("--var", action="append", default=[], help="set var HEX=INT (repeatable)")
    a = ap.parse_args(argv)

    if a.inspect:
        return inspect_file(a.inspect)
    if a.make_cases:
        make_cases(Path(a.src), Path(a.make_cases))
        return 0
    if a.make_stress:
        make_stress_saves(Path(a.src), Path(a.make_stress))
        return 0
    if not a.dst:
        ap.error("specify --inspect, --make-cases, or --out")

    sv = VForceSave.load(a.src)
    if a.copy_from is not None:
        sv.copy_slot(a.copy_from, a.slot)
    if a.stage is not None:
        sv.set_stage(a.slot, a.stage)
    if a.max_stage is not None:
        sv.set_max_stage(a.max_stage)
    if a.pilot_levels is not None:
        sv.set_pilot_levels(a.slot, a.pilot_levels)
    if a.pilot_kills is not None:
        sv.set_pilot_kills(a.slot, a.pilot_kills)
    for spec in a.flag:
        fid, val = spec.split("=")
        sv.set_flag(a.slot, int(fid, 16), bool(int(val)))
    for spec in a.var:
        vid, val = spec.split("=")
        sv.set_var(a.slot, int(vid, 16), int(val, 0))
    sv.save(a.dst)
    return inspect_file(a.dst)


if __name__ == "__main__":
    sys.exit(main())
