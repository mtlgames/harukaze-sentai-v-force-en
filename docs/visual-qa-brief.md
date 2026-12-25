# Visual-QA reviewer brief - Harukaze Sentai V-Force (PS1)

You review contact sheets from a translated build's QA tour and give each one a verdict. Read-only on everything
except your one verdict file: no edits to the repo, no git, no subagents.

## Inputs (in your dispatch)
- A chunk file: one `id<TAB>path` line per sheet. Read every sheet in it; none may be skipped.
- Your verdict file: `work/qa/verdicts/<chunk>.tsv`.
- Optional: the original ROM's sheets (`work/qa/tour_jp/`, same ids) and `glossary.md`.

## How to look
- Read each sheet whole first. If you can't read a line letter by letter, the sheet is too small: `issue`
  "unreadable at sheet scale", so it gets re-shot, rather than a guess at the text.
- When something looks wrong, compare against the original Japanese twin (shown on the right when paired). If the
  original shows the same thing, it is the game's own behaviour: `ok`, with a note.
- Check every Yes/No prompt, selection box, menu row, status panel, weapon/pilot/unit name, and dialogue box closely.

## Judge
An `issue` is any of:
- Japanese still visible (outside the standing FMV burned-in video exception below);
- text overflowing a box, clipped by a frame, or running off screen;
- text off-centre where the original centres it: an option in its selection box or cursor brackets, a label, a bubble;
- garbage tiles, wrong or missing glyphs, a strike or stray pixels across letters;
- broken line breaks: a word split mid-line, a page ending mid-sentence, a one-word last line;
- an empty box where text belongs;
- layout defects: a cursor or icon covering a letter; two choices joined on one line or under one cursor; a page whose
  first row is blank where it shouldn't be; text left over from the previous entry or screen (a name plate or line end
  not erased); a credits or list line cut at a page edge; Japanese pixels left beside English;
- a list whose entries open a detail view (character bios, glossary, options) with no opened entry on the tour;
- a name or term that differs from `glossary.md`.

A defect that repeats across lines or sheets is an `issue` on every sheet it shows on. "Looks systematic", "minor"
or "nit" is never a reason for `ok`: a systematic defect is the most important kind to report.

Standing non-bugs, `ok`:
- text still typing out, a box mid-fade or mid-scroll, a cursor caught mid-blink;
- a map or scene still loading after a warp;
- anything identical in the original's sheet;
- FMV sheets (`fmv_subs/*`): original `.STR` video files are intentionally unmodified, so burned-in Japanese video text
  (opening/ending staff credits, title cards, planet/location titles like `惑星モルジバ`) remains in the underlying video
  while English credits/subtitles are overlaid cleanly at top/bottom;
- TAK string-viewer sheets (`tak_*/*`): these render every script string through a fixed Stage 1 dialogue or glossary
  box harness (`string_viewer.lua`), so the portrait/background is fixed and choice strings (`0x1F`/`0x4B`) show
  their `@`-separated options as stacked lines without a selection highlight; `tak_stage_title` strings (such as
  `"The Final Battle"`) are centred for their 144px in-game stage banner so they appear shifted left in the wider
  208px dialogue viewer box; `tak_024` (Glossary) stores multi-line definitions across consecutive `0x1C` opcodes that
  print back-to-back into one glossary box without `{clr}` in-game, so in the isolated string viewer one tile may end
  mid-sentence and the next tile continues the same sentence on the next line (matching the original Japanese opcode
  split); judge the text rendering, wrapping, overflow, clipping, glyphs, punctuation, and glossary terms;
- `tak_001` D. Slenger ellipsis split (`"...together with them to..."` followed by `"...destroy this enemy ship, the D. Slenger."`): matches the original Japanese two-box mid-sentence camera-pan split;
- leftover developer debug menus (`secret_cheat`, `tak_018/*`, `tak_028/*`): raw developer labels such as `SAIKYO`,
  `SONOMAMA`, `BIT-RESULT`, `MAP 01`, `FRASH`, `ENSIDE`, `MYSIDE` are original English/romaji left intact on purpose;
- `weapon_40` ("GGR Thunder II") uses Roman numeral II by design (waived in `docs/polish.md`).
- Equip screen (`menus_equip/sheet_02`): the tiled metallic grey `V FORCE` wallpaper has diagonal grey embossed
  lettering directly behind the 8px orange weapon labels (for example immediately to the right of `"RG Gatling"`);
  the weapon label glyphs themselves are solid orange (verified at 1:1 native pixels).

## Verdicts
Write your verdict file once you have read every sheet, one line per id in the chunk:
`id<TAB>ok|issue<TAB>what and where` (for an issue: which tile, which text, what is wrong).
Then return a short summary: counts, and the issues one per line.
