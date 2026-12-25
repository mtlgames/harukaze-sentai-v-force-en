# Skill gotchas

One line each: the reference file it belongs in, then the fact.

- `references/setup.md`: `pcsx-redux.exe` (QA fork qa-2, Windows) is a launcher; the window belongs to its child `pcsx-redux.main`. Killing the launcher leaves the emulator running, and its MainWindowHandle is 0.
- `references/setup.md`: PCSX-Redux GUI keyboard input can be tested unattended: post WM_KEYDOWN/WM_KEYUP to the child's window, PrintWindow before and after.
- `references/setup.md`: `emu.py --selfcheck` presses Start by default; a game whose opening movie only skips with circle needs `--mash-key circle` and a `--frames` inside the movie.
- `references/setup.md`: `setup_repo.py --rom` writes one line only; for several discs write `rom.sha1` by hand.
