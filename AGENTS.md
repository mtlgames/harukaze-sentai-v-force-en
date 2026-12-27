# Harukaze Sentai V-Force (PS1, 3 discs) English translation

Skill: translate-retro-game (Claude Code: plugin, enabled in .claude/settings.json); `python tools/skill.py` prints its folder. Read its SKILL.md before ROM, text or QA work. `tools/run_skill.py <script> <args>` runs one of its scripts from any shell.

## Commands (run from repo root)
- Build:    `python -X utf8 build.py`        -> build/vforce_en_disc{1,2,3}.bin + .cue (checks the dump against `rom.sha1` first)
- Check:    `python -X utf8 tools/check.py`  (tests + lint; the pre-commit hook runs this)
- Smoke:    `python -X utf8 tools/run_skill.py emu.py build/vforce_en_disc1.cue --out work/qa/smoke --route tools/routes/boot.txt --smoke` (ends on the title menu)
- Release:  `python -X utf8 tools/release.py --version X.Y` (patch + verify; never publish without the user)
- Clean:    `python -X utf8 "$(python tools/skill.py)/scripts/clean.py"` (published projects: lists rebuildable/downloadable files; `--yes` deletes)
- Warp:     `python -X utf8 tools/run_skill.py scene_states.py regen tools/debug/scenes.tsv --rom build/vforce_en_disc1.cue --warp tools/debug/warp.lua --out work/states --jobs 4` (53 scenes; `--var GOD=1` / `FAST=1` / `NOENC=1`; never ask the user to play to a scene)
- Saves:    `python -X utf8 tools/debug/save.py --make-cases work/saves` (edits from `work/saves/base.mcd`, auto-captured in-game if absent; layout in `tools/debug/save_layout.md`)
- Viewer:   `python -X utf8 tools/debug/viewer.py --ids 000:0,024:0 --box dialogue|glossary --out work/qa/viewer` (renders any TAK string ID in-game, logs `TEXT <id>`)
- New clone: `git config core.hooksPath tools/hooks`, then fetch the tools below with `tools/run_skill.py fetch_emu.py <name>`

## Paths
- Original discs: `rom/Harukaze Sentai V-Force (Japan) (Disc N).bin` + `.cue` (gitignored; SHA-1 in `rom.sha1`, checked by `tools/check_rom.py`).
- Emulator: `tools/pcsx/` (PCSX-Redux QA fork, release qa-2; URL in its `SOURCE.txt`; gitignored). GUI settings: copy `tools/emu-config/pcsx.json` beside the exe and start it with `-portable`. BIOS: `tools/bios/scph5500.bin` (`psx-bios`).
- Tools, same way: mkpsxiso v2.30, armips v0.11.0, xdelta3 v3.1.0.
- Savestates: `work/states/`. Proof shots: `work/qa/shots/`; `docs/screenshots/` holds only the 4 project-page images.
- Text: `script/`. Tables: `tbl/`. Glossary: `glossary.md`. RE notes index: `docs/re/README.md`. Fonts and their licences: `docs/fonts.md`.

## Rulings
- Edit source files (.py .lua .asm .tbl .json) only with the file-edit tool; scripts here read and analyse, never `.replace()` and write back.
- Subagents: dispatch the agent types (translator, reviewer, visual-qa, playtester, graphics) shipped by the plugin as `translate-retro-game:<type>` (Claude Code), `.codex/agents/` (Codex) or `.opencode/agents/` (opencode), never general-purpose: their short tool list cuts each agent's start-up context from ~43k to ~9k tokens.
- The user's decisions, with the options and reasons: `docs/decisions.md`. Read it before asking the user anything; add each new ruling there the same session.
- Player bug reports: GitHub issues (`gh issue list --label bug`). Copy the attached save into `work/states/`, reproduce in the emulator, fix, commit with `Fixes #N`, and update `docs/status.md`.
- Circle confirms and skips movies (`--mash-key circle`); Start does not skip the opening.
- Keyboard in the emulator window: D = circle, X = cross, Z = square, S = triangle, Enter = start, arrows = d-pad.

## Status
`docs/status.md`: done, next, open bugs. `docs/status.json`: each phase's check and whether it passed (rules inside); flip `passes` only after its check exits 0. Update both at the end of every session.
