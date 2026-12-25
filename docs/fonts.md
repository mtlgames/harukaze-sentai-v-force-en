# Fonts

Every font or glyph sheet the build reads ends up inside the released patch, so its licence must allow that. One row
per file; a font with no known licence doesn't go into a release.

| File | Source (URL, version) | Licence | Redistributable in a patch | Used for | Changes made |
|---|---|---|---|---|---|
| `tools/font.py` (VWF 12px & 8px) | Drawn for this project | MIT (same as repo) | yes | 12px dialogue/menu/UI VWF and 8px weapon/status VWF (packed into `ETC/FONT8.DAT`) | - |
| `fonts/RussoOne-Regular.ttf` | Google Fonts, Russo One (Jovanny Lemonad) | OFL 1.1 (`fonts/RussoOne-OFL.txt`) | yes | headings and logo drawn into the graphics by `tools/gfx.py` | none; rasterised |
