# Skill gotchas

One line each: the reference file it belongs in, then the fact.

- `references/setup.md`: `pcsx-redux.exe` (QA fork qa-2, Windows) is a launcher; the window belongs to its child `pcsx-redux.main`. Killing the launcher leaves the emulator running, and its MainWindowHandle is 0.
- `references/setup.md`: PCSX-Redux GUI keyboard input can be tested unattended: post WM_KEYDOWN/WM_KEYUP to the child's window, PrintWindow before and after.
- `references/setup.md`: `emu.py --selfcheck` presses Start by default; a game whose opening movie only skips with circle needs `--mash-key circle` and a `--frames` inside the movie.
- `references/setup.md`: `setup_repo.py --rom` writes one line only; for several discs write `rom.sha1` by hand.
- `references/qa.md`: PCSX-Redux Lua scripts run with cwd inside `tools/pcsx/`, so scripts reading repo files must resolve paths via `(ROOT or "") .. "..."`.
- `references/qa.md`: Under PCSX-Redux `--debugger`, placing a PC breakpoint inside an R3000 load delay slot can hang execution; hook function entry points or non-delay-slot instructions instead.
- `references/qa.md`: Pairing 3-column 1:1 full-frame contact sheets EN|JP (~1940px wide) triggers Vision API downscaling and unreadable 8px/12px glyphs; use `cols=1, zoom=2` with at most 3 tiles per sheet (640x1448, paired 1284x1448) for zero downscaling.
