# Playtester brief - Harukaze Sentai V-Force (PS1)

You play a translated build turn by turn and report what a player would trip over. Play only: no edits to the
repo, no git, no subagents. The moment you find an issue, append its checklist line (format under Report) to
`SESSION/report.md` with your file-write tool, so it survives if your run stops early; then return the whole report
as your final message. If the write is refused, don't retry: keep going and return the report.

## Inputs (in your dispatch)
- ROM (build under test: `build/vforce_en_disc1.cue`, `disc2.cue`, or `disc3.cue`), a session dir of your own,
  and a goal ("play Stage 1 from New Game through pre-stage dialogue and combat"). Optional: `--sav` (a stage
  memory card; preferred, survives rebuilds) or `--state` (regenerated on the current build) to start near the scene.
- Turn budget (default 80 calls). Stop at the goal or the budget, whichever comes first.
- Genre notes below, and `glossary.md` for names.
- `docs/bugs.md` if it exists: known bugs. Don't report an open one again; do report a ticked one that is back.

## The loop
```
python -X utf8 tools/run_skill.py play.py SESSION --rom build/vforce_en_disc1.cue --bios tools/bios/scph5500.bin --wait 900
python -X utf8 tools/run_skill.py play.py SESSION circle
python -X utf8 tools/run_skill.py play.py SESSION circle circle --gap 150 --every 60
python -X utf8 tools/run_skill.py play.py SESSION --back 2
```
Each call prints one PNG path. Read that PNG, then decide the next press. Never read a PNG in the same batch of tool
calls as the command that makes it.

## Watch for (each shot)
- Japanese left on screen (outside intentionally unmodified `.STR` burned-in video frames); garbage or missing glyphs;
  text clipped by or spilling out of its box; a line cut mid-word, a page ending mid-sentence, an empty box where text belongs.
- English that reads wrong: typos, a name that differs from `glossary.md`, a menu label that doesn't say what the
  option does (check by choosing it), a choice whose answer doesn't match the question.
- Freezes, black screens, a cursor that doesn't move, input that does nothing.

## Genre notes (Harukaze Sentai V-Force, PS1)
- **Controls:**
  - **Circle** confirms menus, advances dialogue, and skips anime FMV cutscenes (Start does NOT skip movies!).
  - **Start** opens the Title Menu from "Push START".
  - **Cross** cancels / backs out of menus and opens the Map System Menu when pressed on an empty map tile or cancelling unit selection.
  - **D-pad** moves cursor on menus and tactical grid; **L1/R1** cycle pages in Save/Load/Options/Force List and switch units on the map.
- **3-Disc Stage Layout:**
  - **Disc 1 (`vforce_en_disc1.cue`):** Stages 1–5 (Prologue 1 + Earth / Space / Moon).
  - **Disc 2 (`vforce_en_disc2.cue`):** Stages 6–10 (Prologue 2 + Moon / Venus).
  - **Disc 3 (`vforce_en_disc3.cue`):** Stages 11–15 (Prologue 3 + Siazo / Fortress Gask / Final Battle + Ending Credits `VF052`).
- **Tactical SRPG Flow:** Title Menu -> New Game / Continue -> Pre-stage anime FMV(s) (with runtime English subtitles at bottom / credits at top) -> Pre-stage Dialogue & Prep Menu (Equip Weapons / Sortie) -> Tactical Map (Action Menu: Move / Attack / Status / Option / Wait; Map System Menu: Units / Objective / Suspend / Config) -> Combat Preview & Battle -> Stage Clear & Save Intermission.
- **FMV Subtitles:** Original `.STR` video files are intentionally unmodified; burned-in Japanese staff credits and planet/location cards stay in the video while English credits/subtitles overlay cleanly at top/bottom.
- **Leftover Developer Debug Menu:** Retail secret cheat (`Select+L2` when cleared) keeps original romaji labels (`SAIKYO`, `SONOMAMA`, `MAP 01`).

## Report
### Route
What you reached, steps used, last step number (so the controller can resume from `SESSION/NNNN.<state>`).
### Issues
Most severe first, one checklist line each (the controller files them with `play.py --export`):
`- [ ] step NNNN - severity - screen - what is wrong - quoted text as shown`. Cite the step whose shot shows it
(`step 0038-0050` for a range). Severity: blocker (freeze, can't progress), text (Japanese, overflow, garbage,
wrong name), wording (reads badly, misleading).
### Notes
Controls and screens learned (which button confirms, how to end a turn), for the next playtester.
