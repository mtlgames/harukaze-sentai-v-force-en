"""Build the three discs: rom/*.cue -> unpack -> (patch) -> mkpsxiso -> build/vforce_<lang>_disc<N>.bin + .cue.

Refuses any dump that isn't pinned in rom.sha1.
Usage:
    python -X utf8 build.py                         # build all 3 discs (en)
    python -X utf8 build.py --disc 1                # build disc 1 only
    python -X utf8 build.py --disc 1 --marker       # build Phase 5 marker disc
    python -X utf8 build.py --identity --fresh      # force fresh unpack + unmodified repack
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sys
from typing import Callable

ROOT = Path(__file__).resolve().parent
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))
import check_rom
import disc as disc_io
import export_boxes
import insert as insert_mod

DISCS = (1, 2, 3)
DEFAULT_LANG = "en"


def source(disc: int) -> Path:
    return ROOT / f"rom/Harukaze Sentai V-Force (Japan) (Disc {disc}).bin"


def source_cue(disc: int) -> Path:
    return source(disc).with_suffix(".cue")


def target(disc: int, lang: str = DEFAULT_LANG, out_dir: Path | None = None) -> Path:
    base = Path(out_dir) if out_dir is not None else ROOT / "build"
    return base / f"vforce_{lang}_disc{disc}.bin"


def cue(disc: int, lang: str = DEFAULT_LANG, out_dir: Path | None = None) -> str:
    return f'FILE "{target(disc, lang=lang, out_dir=out_dir).name}" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'


def _pinned_sha1s() -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in (ROOT / "rom.sha1").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        sha1, name = line.split(None, 1)
        pins[name.strip().lstrip("*")] = sha1.lower()
    return pins


def ensure_unpacked(disc: int, unpack_root: Path | None = None, *, fresh: bool = False) -> Path:
    """Return path to pristine unpacked disc dir (unpack_root/disc<N>), unpacking with dumpsxiso if absent or stale."""
    base = Path(unpack_root) if unpack_root is not None else ROOT / "work" / "unpack"
    unpack_dir = base / f"disc{disc}"
    stamp = unpack_dir / ".rom_sha1"
    rel_src = source(disc).relative_to(ROOT).as_posix()
    want_sha1 = _pinned_sha1s().get(rel_src, "")

    if not fresh and (unpack_dir / "layout.xml").is_file() and (unpack_dir / "tree").is_dir():
        if stamp.is_file() and stamp.read_text(encoding="ascii").strip() == want_sha1:
            return unpack_dir

    disc_io.unpack_disc(source_cue(disc), unpack_dir)
    if want_sha1:
        stamp.write_text(want_sha1 + "\n", encoding="ascii")
    return unpack_dir


def build(
    disc: int,
    *,
    lang: str = DEFAULT_LANG,
    out_dir: Path | None = None,
    unpack_root: Path | None = None,
    stage_root: Path | None = None,
    fresh: bool = False,
    identity: bool = False,
    marker: bool = False,
    overrides: dict[str, str] | None = None,
    patch_fn: Callable[[Path, int, str], None] | None = None,
) -> Path:
    """Unpack (cached unless fresh), stage via hardlinks, apply patches (unless identity), and repack with mkpsxiso."""
    unpack_dir = ensure_unpacked(disc, unpack_root=unpack_root, fresh=fresh)
    stage_base = Path(stage_root) if stage_root is not None else ROOT / "work" / "stage"
    tag = f"{lang}_marker" if marker else lang
    stage_dir = stage_base / f"{tag}_disc{disc}"
    layout_xml = disc_io.stage_tree(unpack_dir, stage_dir)

    if not identity:
        if patch_fn is not None:
            patch_fn(stage_dir, disc, lang)
        else:
            out_base = Path(out_dir) if out_dir is not None else ROOT / "build"
            writes_out = out_base / f"writes_{tag}_disc{disc}.txt"
            strings_out = (out_base / "strings.tsv") if (disc == 1 and not marker) else None
            tak_meta_out = (out_base / "tak_meta.lua") if (disc == 1 and not marker) else None
            insert_mod.patch_tree(
                stage_dir,
                disc,
                lang,
                marker=marker,
                overrides=overrides,
                writes_out=writes_out,
                strings_out=strings_out,
                tak_meta_out=tak_meta_out,
            )
            if disc == 1 and not marker:
                export_boxes.export_qa_text_tsv(ROOT / "script", out_base / "text.tsv", lang=lang)

    out_bin = target(disc, lang=tag, out_dir=out_dir)
    out_cue = out_bin.with_suffix(".cue")
    disc_io.pack_disc(layout_xml, out_bin, out_cue)
    shutil.rmtree(stage_dir, ignore_errors=True)
    return out_bin


def _parse_overrides(items: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items or []:
        k, sep, v = item.partition("=")
        if not sep:
            raise ValueError(f"--override wants ID=TEXT, got {item!r}")
        out[k.strip()] = v
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build Harukaze Sentai V-Force PS1 disc images.")
    ap.add_argument("--lang", default=DEFAULT_LANG, help="target language code (default: en)")
    ap.add_argument("--disc", type=int, nargs="+", choices=DISCS, default=list(DISCS), help="discs to build (1 2 3)")
    ap.add_argument("--out", type=Path, default=None, help="output directory (default: build/)")
    ap.add_argument("--fresh", action="store_true", help="re-unpack original discs with dumpsxiso before building")
    ap.add_argument("--identity", action="store_true", help="build unmodified identity images (skip patches)")
    ap.add_argument("--marker", action="store_true", help="build Phase 5 marker image replacing all text with [id] markers")
    ap.add_argument("--override", action="append", help="override one string ID=TEXT (repeatable; useful for torture/stress builds)")
    args = ap.parse_args(argv)

    check_rom.check()
    overrides = _parse_overrides(args.override)
    (args.out or (ROOT / "build")).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=len(args.disc)) as pool:
        futs = [
            pool.submit(
                build,
                d,
                lang=args.lang,
                out_dir=args.out,
                fresh=args.fresh,
                identity=args.identity,
                marker=args.marker,
                overrides=overrides or None,
            )
            for d in args.disc
        ]
        for fut in futs:
            path = fut.result()
            try:
                label = path.relative_to(ROOT)
            except ValueError:
                label = path
            print("built", label)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
