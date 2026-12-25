"""Redraw the graphics text in English (docs/re/graphics.md G01-G29).

    python -X utf8 tools/gfx.py [--out gfx/out]    write original/English PNG pairs for review

build() returns {disc path: new bytes} for the build. Words: gfx/labels.tsv; the logo, wallpaper, splash and battle
banners have a function each. Fonts: tools/font.py for labels, fonts/RussoOne-Regular.ttf for lettering.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "tools"))
import bpe  # noqa: E402
import font as font_mod  # noqa: E402

RUSSO = ROOT / "fonts/RussoOne-Regular.ttf"
PARTS_SIZE = {0x120: (32, 48), 0x420: (32, 24), 0x5A0: (32, 24), 0x720: (32, 16), 0x820: (32, 16), 0x920: (32, 16),
              0xA20: (32, 16), 0xB20: (32, 16), 0xC20: (40, 16), 0xD60: (40, 16), 0xEA0: (40, 16), 0xFE0: (44, 16),
              0x1180: (16, 8), 0x11C0: (32, 8), 0x1240: (32, 8), 0x12C0: (32, 8), 0x13C0: (16, 16), 0x1440: (16, 16)}


# ---- pixel formats ----
def rgb555(raw):
    v = np.frombuffer(raw, "<u2").astype(int)
    return np.stack([(v >> s & 31) * 255 // 31 for s in (0, 5, 10)], 1).astype(np.uint8)


def nibbles(raw, w, h):
    a = np.frombuffer(raw, np.uint8)[:w * h // 2]
    return np.stack([a & 15, a >> 4], 1).reshape(h, w)


def pack4(px):
    f = px.reshape(-1, 2)
    return (f[:, 0] | f[:, 1] << 4).astype(np.uint8).tobytes()


def bg0_decode(d):
    assert d[:4] == b"BG0\0" and struct.unpack_from("<2H", d, 8) == (40, 30)
    tiles = nibbles(d[0x4E0:], 8, (len(d) - 0x4E0) // 32 * 8).reshape(-1, 8, 8)
    grid = np.frombuffer(d, np.uint8, 1200, 0x30).reshape(30, 40)
    return tiles[grid].swapaxes(1, 2).reshape(240, 320).copy()


def bg0_encode(d, px):
    """The same screen with new pixels; tile numbers are one byte, so 256 tiles at most."""
    cells = px.reshape(30, 8, 40, 8).swapaxes(1, 2).reshape(1200, 8, 8)
    index, tiles, grid = {}, [], bytearray()
    for c in cells:
        key = c.tobytes()
        if key not in index:
            index[key] = len(tiles)
            tiles.append(pack4(c))
        if len(tiles) > 256:
            raise ValueError("more than 256 different tiles on one status screen")
        grid.append(index[key])
    out = bytearray(d[:0x30]) + grid + b"".join(tiles)
    struct.pack_into("<H", out, 6, len(tiles))
    struct.pack_into("<H", out, 12, len(out))
    return bytes(out)


def tim_parts(d):
    """(pixel offset, width, height, 256x3 palette) of an 8bpp TIM."""
    magic, flags, clut = struct.unpack_from("<3I", d, 0)
    assert magic == 0x10 and flags == 9, "8bpp TIM with a CLUT expected"
    at = 8 + clut
    w, h = struct.unpack_from("<2H", d, at + 8)
    return at + 12, w * 2, h, rgb555(d[20:20 + 512])


# ---- drawing ----
def glyphs(px, x, y, text, ink, shadow, size):
    """Text in the project's pixel font with the 1 px right-down shadow the game's own labels have."""
    raw = font_mod.RAW_VWF12 if size == 12 else font_mod.RAW_VWF8
    widths = (font_mod.build_vwf12_tables if size == 12 else font_mod.build_vwf8_tables)()[2]
    points = []
    for ch in text:
        if ch != " ":
            if ch not in raw:
                raise ValueError(f"no {size} px glyph for {ch!r}")
            points += [(x + c, y + r) for r, row in enumerate(raw[ch][1]) for c, v in enumerate(row) if v == "#"]
        x += 4 if ch == " " else widths[ch]
    h, w = px.shape
    for gx, gy in points:
        if not (0 <= gx < w and 0 <= gy < h):
            raise ValueError(f"{text!r} runs off its {w}x{h} sheet at {gx},{gy}")
        if shadow is not None and gx + 1 < w and gy + 1 < h:
            px[gy + 1, gx + 1] = shadow
    for gx, gy in points:
        px[gy, gx] = ink


def lettering(text, size, xscale=1.0, slant=0.0):
    """Boolean mask of RussoOne lettering, cropped to its ink."""
    f = ImageFont.truetype(str(RUSSO), size * 4)
    l, t, r, b = f.getbbox(text)
    big = Image.new("L", (r - l + 8, b - t + 8))
    ImageDraw.Draw(big).text((4 - l, 4 - t), text, font=f, fill=255)
    if slant:
        extra = int(big.height * slant)
        big = big.transform((big.width + extra, big.height), Image.AFFINE, (1, slant, -extra, 0, 1, 0), Image.BILINEAR)
    small = big.resize((max(1, round(big.width / 4 * xscale)), round(big.height / 4)), Image.BOX)
    m = np.array(small) > 110
    ys, xs = np.where(m)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def fit(text, w, h, slant=0.0):
    """Lettering scaled to exactly h rows and at most w columns."""
    size = next(s for s in range(6, 200) if lettering(text, s, 1.0, slant).shape[0] >= h)
    m = lettering(text, size, 1.0, slant)
    return m if m.shape[1] <= w else lettering(text, size, w / m.shape[1] * 0.995, slant)[:, :w]


def grow(m, n=1):
    for _ in range(n):
        p = np.pad(m, 1)
        m = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:] | p[:-2, :-2] | p[2:, 2:] | p[:-2, 2:] | p[2:, :-2]
    return m


def shift(m, dx, dy):
    out = np.zeros_like(m)
    h, w = m.shape
    out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = m[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def nearest(rgb, pal, usable):
    """Palette index for each colour, among the usable entries."""
    use = np.array(sorted(usable))
    d = ((rgb.reshape(-1, 1, 3).astype(int) - pal[use].astype(int)) ** 2).sum(2)
    return use[d.argmin(1)].reshape(rgb.shape[:-1]).astype(np.uint8)


# ---- labels (G04-G09, G12-G29) ----
def rows():
    for line in (ROOT / "gfx/labels.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            sheet, clear, at, ink, size, en, _jp = line.split("\t")
            yield (sheet, tuple(map(int, clear.split(","))) if clear else None, tuple(map(int, at.split(","))),
                   int(ink, 16), int(size), en)


def wipe_panel(px, rect):
    """Panel background is one 8 px wide pattern per row: put back each column phase's commonest colour in that row."""
    x, y, w, h = rect
    lo, hi = max(0, x - 32) // 8 * 8, min(320, x + w + 32)
    for r in range(y, y + h):
        # stop at the panel's own frame (white)
        left = x
        while left > lo and px[r, left - 1] != 15:
            left -= 1
        right = x + w
        while right < hi and px[r, right] != 15:
            right += 1
        for phase in range(8):
            cols = [c for c in range(left, right) if c % 8 == phase]
            inner = [c for c in range(x, x + w) if c % 8 == phase]
            seen = Counter(int(v) for v in px[r, cols] if v in range(6, 14))
            if inner:
                px[r, inner] = seen.most_common(1)[0][0] if seen else 4


def labels(sts, parts):
    shots = {}
    for sheet, clear, at, ink, size, en in rows():
        if sheet.startswith("sts"):
            px = sts[int(sheet[3:])]
            if clear:
                wipe_panel(px, clear)
            glyphs(px, *at, en, ink, 4, size)
        else:
            off = int(sheet, 16)
            if off not in shots:
                w, h = PARTS_SIZE[off]
                shots[off] = nibbles(parts[off:], w, h)
            px = shots[off]
            x, y, w, h = clear
            boxed = off in (0x720, 0x820)
            if boxed:
                px[y:y + h, x:x + w] = 8
            else:
                keep = px[y:y + h, x:x + w]
                keep[(keep == 6) | (keep == 8) | (keep == 5)] = 2
            glyphs(px, *at, en, ink, None if boxed else 8, size)
    for off, px in shots.items():
        raw = pack4(px)
        parts[off:off + len(raw)] = raw


def buttons(px):
    """G04: the four command buttons; Weapon needs the Option button's width."""
    def box(x0, y0, x1, y1, word):
        px[y0:y1 + 1, x0:x1 + 1] = 2
        for r in range(y0 + 1, y1):
            for c in range(x0 + 1, x1):
                px[r, c] = PANEL[r, c % 8]
        glyphs(px, x0 + (x1 - x0 + 2 - font_mod.vwf12_width(word)) // 2, y0 + 3, word, 15, 4, 12)

    PANEL = np.zeros((240, 8), np.uint8)
    for r in range(56, 128):
        for phase in range(8):
            seen = Counter(int(v) for v in px[r, 16 + phase:72:8] if v in range(6, 14))
            PANEL[r, phase] = seen.most_common(1)[0][0] if seen else 4
    box(21, 68, 65, 85, "Weapon")
    for (x0, y0, x1, y1), word in (((1, 87, 31, 104), "Unit"), ((56, 87, 86, 104), "Pilot"), ((22, 106, 64, 123), "Option")):
        box(x0, y0, x1, y1, word)


def badge(parts, off, word):
    """G28, G29: 16x16 buff badge in the 3x5 letters of the ECM badge."""
    small = {"D": ["##.", "#.#", "#.#", "#.#", "##."], "C": [".##", "#..", "#..", "#..", ".##"], "Y": ["#.#", "#.#", ".#.", ".#.", ".#."],
             "B": ["##.", "#.#", "##.", "#.#", "##."], "A": [".#.", "#.#", "###", "#.#", "#.#"], "R": ["##.", "#.#", "##.", "#.#", "#.#"]}
    px = nibbles(parts[off:], 16, 16)
    px[3:13, 2:14] = 9
    px[3:13, 0:2] = (7, 15)
    px[3:13, 14:16] = (15, 7)
    for n, ch in enumerate(word):
        for r, row in enumerate(small[ch]):
            for c, v in enumerate(row):
                if v == "#":
                    x, y = 2 + n * 4 + c, 5 + r
                    px[y + 1, min(x + 1, 13)] = 1 if px[y + 1, min(x + 1, 13)] != 6 else 6
                    px[y, x] = 6
    raw = pack4(px)
    parts[off:off + len(raw)] = raw


# ---- battle banners (G10, G11) ----
def banner(spr, word):
    w, h = struct.unpack_from("<2H", spr, 8)
    m = np.zeros((h, w), bool)
    letters = [fit(c, 10, h - 5) for c in word]
    gap = 2 if sum(c.shape[1] for c in letters) + 2 * len(word) <= w - 4 else 1
    face = np.hstack([np.pad(c, ((0, h - 5 - c.shape[0]), (0, gap))) for c in letters])[:, :-gap]
    x = (w - face.shape[1]) // 2
    m[2:2 + face.shape[0], x:x + face.shape[1]] = face
    px = np.zeros((h, w), np.uint8)
    edge = grow(m)
    px[shift(edge, 1, 1)] = 15  # white rim lower right, as on the original
    px[edge] = 14
    px[m] = np.repeat(1 + np.arange(h) // 2 % 7, w).reshape(h, w)[m]
    return spr[:0x30] + pack4(px)


# ---- 8bpp art (G01-G03) ----
def art(d, draw):
    at, w, h, pal = tim_parts(d)
    px = np.frombuffer(d, np.uint8, w * h, at).reshape(h, w).copy()
    new = draw(px, pal)
    return d[:at] + new.tobytes() + d[at + w * h:]


def title(px, pal):
    """G01: keep the V emblem, put FORCE where the kana stood, HARUKAZE SENTAI above."""
    used = set(np.unique(px))
    old, rgb = px.copy(), pal[px].astype(int)
    h, w = px.shape
    yy, xx = np.mgrid[:h, :w]
    blank = int(px[2, 2])
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    blue = (b > 90) & (b > r * 2) & (b > g * 1.3)
    # the V's own arm: blue left of the kana, plus the bar along the top
    arm = blue & ~((yy > 100) & (xx > 138)) & (yy > 60)
    keep = grow(arm, 2) & (r + g + b > 60) & ~((r > b * 1.25) & (r > 70))
    keep |= (yy >= 62) & (yy < 86) & ~((xx > 100) & (yy > 82))
    keep |= (xx < 104) & (yy >= 62)
    keep &= ~((r > 90) & (g < 60) & (b < 60) & (yy < 72))  # feet of the red kana
    keep &= ~((xx > 100) & (xx < 205) & (yy < 74))  # their shadow and small star; the bar starts at 74
    star = blue & (xx > 190) & (yy > 95)
    star = grow(star, 2) & (r + g + b > 60) & ~((r > b * 1.25) & (r > 70)) & (xx > 196)
    star |= (px != blank) & (xx > 220) & (yy > 106) & (r + g + b > 60) & ~((r > b * 1.25) & (r > 70))
    out = np.where(keep, old, blank).astype(np.uint8)

    face = fit("FORCE", 98, 40)
    m = np.zeros((h, w), bool)
    m[91:91 + face.shape[0], 118:118 + face.shape[1]] = face
    plate = grow(m, 3)
    canvas = np.zeros((h, w, 3), int)
    streak = np.random.default_rng(5).integers(-14, 15, (h, 1)) + np.random.default_rng(6).integers(-6, 7, (h, w))
    canvas[plate] = (np.array([176, 176, 214]) + streak[..., None])[plate]
    canvas[plate & ~shift(plate, 1, 1)] = (236, 236, 255)
    canvas[plate & ~shift(plate, -1, -1)] = (110, 104, 150)
    t = ((yy - 91) / 40)[..., None].clip(0, 1)
    body = np.array([150, 84, 8]) * (1 - t) + np.array([96, 30, 0]) * t + streak[..., None]
    canvas[m] = body[m]
    canvas[m & ~shift(m, -2, 0)] = (112, 0, 0)
    canvas[m & ~shift(m, 0, -2)] = (88, 0, 0)
    canvas[m & ~shift(m, 2, 0)] = (255, 176, 24)
    canvas[m & ~shift(m, 0, 2)] = (255, 248, 208)
    drop = shift(plate, 5, 5) & ~plate
    dark = nearest(np.array([[24, 16, 32]]), pal, used - {blank})[0]
    front = arm | (keep & (xx < 104))
    out[drop & ~keep] = dark
    put = plate & ~front & ~(keep & (yy < 86))
    out[put] = nearest(canvas.clip(0, 255), pal, used - {blank})[put]

    out[star] = old[star]
    head = fit("HARUKAZE SENTAI", 146, 14, 0.25)
    top = np.zeros((h, w), bool)
    top[50:50 + head.shape[0], 88:88 + head.shape[1]] = head
    out[shift(top, 3, 2) & ~keep] = dark
    out[top] = nearest(np.array([[208, 0, 0]]), pal, used)[0]
    return out


def wallpaper(px, pal):
    """G02: the silver watermark, one stamp repeated. The stripes run along the diagonals, so the clean metal is each
    diagonal's median; the V keeps its own pixels and FORCE is embossed where the kana stood."""
    used = set(np.unique(px))
    lum = pal[px].astype(float).mean(2)
    h, w = px.shape
    yy, xx = np.mgrid[:h, :w]
    diag = (xx + yy).ravel()
    order = np.argsort(diag, kind="stable")
    cuts = np.searchsorted(diag[order], np.arange(1, h + w))
    med = np.array([np.median(v) if len(v) else 0 for v in np.split(lum.ravel()[order], cuts)])
    metal = med[xx + yy]
    face = fit("FORCE", 37, 13)
    stamps = [((4 if row % 2 else 36) + 64 * col, 1 + 32 * row) for row in range(8) for col in range(-1, 5)]
    for sx, sy in stamps:
        x0, y0, x1, y1 = sx + 14, sy + 6, sx + 58, sy + 28
        area = (xx >= x0) & (xx < x1) & (yy >= y0) & (yy < y1) & ~((yy - y0) < 13 - (xx - x0))
        lum = np.where(area, metal, lum)
        big = np.zeros((h + 80, w + 160), bool)
        big[y0 + 1 + 40:y0 + 1 + 40 + face.shape[0], x0 + 3 + 80:x0 + 3 + 80 + face.shape[1]] = face
        m = big[40:40 + h, 80:80 + w]
        lum = np.where(m, metal - 14, lum)
        lum = np.where(m & ~shift(m, 1, 1), metal + 44, lum)
        lum = np.where(shift(m, 1, 1) & ~m, metal - 60, lum)
    return nearest(np.repeat(lum[..., None], 3, 2).clip(0, 255), pal, used)


def splash(px, pal):
    """G03: the company name under the VING logo."""
    used = set(np.unique(px))
    rgb = pal[px].astype(float)
    y0, y1, x0, x1 = 152, 180, 82, 250
    # brushed metal: blend the clean strips above and below, keep the grain of the strip below
    above, below = rgb[y0 - 1, x0:x1], rgb[y1:y1 + 6, x0:x1].mean(0)
    grain = rgb[y1 + 4:y1 + 4 + (y1 - y0), x0:x1] - rgb[y1 + 4:y1 + 4 + (y1 - y0), x0:x1].mean()
    smooth = lambda v: np.stack([np.convolve(np.pad(v[:, c], 12, "edge"), np.ones(25) / 25, "valid") for c in range(3)], 1)  # noqa: E731
    t = np.linspace(0, 1, y1 - y0)[:, None, None]
    metal = smooth(above) * (1 - t) + smooth(below) * t + (grain - np.array([[smooth(g)] for g in grain]).reshape(grain.shape))
    out = px.copy()
    out[y0:y1, x0:x1] = nearest(metal.clip(0, 255), pal, used)
    name = fit("VING CO., LTD.", 156, 15)
    m = np.zeros(px.shape, bool)
    left = 165 - name.shape[1] // 2
    m[156:156 + name.shape[0], left:left + name.shape[1]] = name
    out[shift(m, 1, 1) & ~m] = nearest(np.array([[40, 48, 56]]), pal, used)[0]
    out[m] = nearest(np.array([[248, 248, 248]]), pal, used)[0]
    return out


# ---- build ----
def sources(tree):
    return {p: (tree / p).read_bytes() for p in ("ETC/STS_BG.BPE", "ETC/EFFECT.PAC", "ETC/PARTS.DAT", "WALL/WALL.BPE", "WALL/WALL2.BPE")}


def build(tree):
    """({path: new file}, {name: (original, English) RGB pictures})."""
    src, out, pairs = sources(tree), {}, {}
    sts_raw, _ = bpe.unpack_bpe_archive(src["ETC/STS_BG.BPE"])
    sts = [bg0_decode(d) for d in sts_raw]
    before = [s.copy() for s in sts]
    parts = bytearray(src["ETC/PARTS.DAT"])
    buttons(sts[0])
    labels(sts, parts)
    badge(parts, 0x13C0, "DCY")
    badge(parts, 0x1440, "BAR")
    new = {n: bg0_encode(d, sts[n]) for n, d in enumerate(sts_raw)}
    out["ETC/STS_BG.BPE"] = bpe.patch_bpe_archive(src["ETC/STS_BG.BPE"], new)
    out["ETC/PARTS.DAT"] = bytes(parts)
    for n, d in enumerate(sts_raw):
        assert (bg0_decode(new[n]) == sts[n]).all()
        pal = rgb555(d[0x10:0x30])
        pairs[f"sts{n}"] = pal[before[n]], pal[sts[n]]
    pal = rgb555(sts_raw[0][0x10:0x30]).copy()
    pal[[2, 5, 6, 7, 8, 9, 15, 1]] = [(40, 60, 90), (248, 88, 248), (248, 168, 0), (0, 0, 0), (0, 0, 24), (0, 0, 120), (248, 248, 248), (120, 0, 120)]
    for off, (w, h) in PARTS_SIZE.items():
        pairs[f"parts_{off:04x}"] = pal[nibbles(src["ETC/PARTS.DAT"][off:], w, h)], pal[nibbles(parts[off:], w, h)]

    fx, align = bpe.unpack_archive(src["ETC/EFFECT.PAC"])
    for n, word in ((14, "DAMAGE"), (15, "CRITICAL")):
        w, h = struct.unpack_from("<2H", fx[n], 8)
        p, old = rgb555(fx[n][0x10:0x30]), fx[n]
        fx[n] = banner(old, word)
        pairs[f"effect{n}"] = p[nibbles(old[0x30:], w, h)], p[nibbles(fx[n][0x30:], w, h)]
    out["ETC/EFFECT.PAC"] = bpe.pack_archive(fx, align=align)

    for path, jobs in (("WALL/WALL.BPE", {1: title, 6: wallpaper}), ("WALL/WALL2.BPE", {1: splash})):
        raw, _ = bpe.unpack_bpe_archive(src[path])
        done = {n: art(raw[n], fn) for n, fn in jobs.items()}
        for n in done:
            at, w, h, p = tim_parts(raw[n])
            pairs[f"{Path(path).stem.lower()}{n}"] = tuple(p[np.frombuffer(d, np.uint8, w * h, at).reshape(h, w)] for d in (raw[n], done[n]))
        out[path] = bpe.patch_bpe_archive(src[path], done)
    return out, pairs


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "work/gfx")
    a = ap.parse_args()
    files, pairs = build(ROOT / "work/unpack/disc1/tree")
    a.out.mkdir(parents=True, exist_ok=True)
    for name, (old, en) in pairs.items():
        Image.fromarray(old).save(a.out / f"{name}.jp.png")
        Image.fromarray(en).save(a.out / f"{name}.en.png")
    for path, data in files.items():
        print(path, (ROOT / "work/unpack/disc1/tree" / path).stat().st_size, "->", len(data))
