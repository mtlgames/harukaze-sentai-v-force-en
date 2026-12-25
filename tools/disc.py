"""PS1 disc unpack/stage/repack helpers wrapping tools/mkpsxiso (dumpsxiso + mkpsxiso).

Always passes relative '-x tree -s layout.xml' inside the unpack directory so layout.xml never pins an absolute path
to a pristine tree when staging patched builds.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def _find_tool(name: str) -> Path:
    base = ROOT / "tools" / "mkpsxiso"
    candidates = sorted(base.rglob(f"{name}.exe")) + sorted(base.rglob(name))
    for p in candidates:
        if p.is_file():
            return p
    found = shutil.which(name)
    if found:
        return Path(found)
    raise FileNotFoundError(f"{name} not found under {base} or on PATH; run tools/run_skill.py fetch_emu.py mkpsxiso")


def dumpsxiso_exe() -> Path:
    return _find_tool("dumpsxiso")


def mkpsxiso_exe() -> Path:
    return _find_tool("mkpsxiso")


def unpack_disc(cue_or_bin: Path, out_dir: Path) -> Path:
    """Unpack a PS1 disc image into out_dir/tree with relative out_dir/layout.xml."""
    src = Path(cue_or_bin).resolve()
    out_dir = Path(out_dir).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [str(dumpsxiso_exe()), "-q", "-x", "tree", "-s", "layout.xml", str(src)]
    r = subprocess.run(cmd, cwd=out_dir, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"dumpsxiso failed ({r.returncode}): {r.stdout}\n{r.stderr}")
    layout = out_dir / "layout.xml"
    text = layout.read_text(encoding="utf-8")
    if 'source="tree"' not in text:
        raise RuntimeError(f"{layout} does not use relative source=\"tree\" path")
    return layout


def stage_tree(src_unpack_dir: Path, stage_dir: Path) -> Path:
    """Create a staged copy of an unpacked disc using hardlinks for untouched files (zero extra disk space)."""
    src_unpack_dir = Path(src_unpack_dir).resolve()
    stage_dir = Path(stage_dir).resolve()
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_unpack_dir / "layout.xml", stage_dir / "layout.xml")

    src_tree = src_unpack_dir / "tree"
    dst_tree = stage_dir / "tree"
    for dirpath, dirnames, filenames in os.walk(src_tree):
        rel_dir = Path(dirpath).relative_to(src_tree)
        (dst_tree / rel_dir).mkdir(parents=True, exist_ok=True)
        for fn in filenames:
            src_f = Path(dirpath) / fn
            dst_f = dst_tree / rel_dir / fn
            try:
                os.link(src_f, dst_f)
            except OSError:
                shutil.copy2(src_f, dst_f)
    return stage_dir / "layout.xml"


def write_staged_file(stage_dir: Path, rel_path: str, data: bytes) -> Path:
    """Safely replace a file inside a staged tree, breaking any hardlink so the pristine unpack is never mutated."""
    dst = Path(stage_dir) / "tree" / rel_path
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    dst.write_bytes(data)
    return dst


def pack_disc(layout_xml: Path, out_bin: Path, out_cue: Path) -> Path:
    """Build a PS1 .bin + .cue image from layout_xml via mkpsxiso."""
    layout_xml = Path(layout_xml).resolve()
    out_bin = Path(out_bin).resolve()
    out_cue = Path(out_cue).resolve()
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    out_cue.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(mkpsxiso_exe()),
        "-y",
        "-q",
        "-o",
        str(out_bin),
        "-c",
        str(out_cue),
        layout_xml.name,
    ]
    r = subprocess.run(cmd, cwd=layout_xml.parent, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"mkpsxiso failed ({r.returncode}): {r.stdout}\n{r.stderr}")
    return out_bin
