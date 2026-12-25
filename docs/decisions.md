# Decisions

The user's rulings on scope, style and trade-offs, newest last. Read before asking the user anything; if a later
decision replaces one, mark the old one "replaced by D<n>" instead of deleting it. Binding term spellings live in
`glossary.md`; this file holds the why.

D1-D9 are the owner's standing answers for unattended runs (harness prompt), not answers given for this game alone.

| # | Date | Question | Options offered | Decision and reason |
|---|---|---|---|---|
| D1 | 2026-12-25 | Honorifics and name order | keep (-san), drop; JP or Western order | Keep honorifics; Western order (given name first). |
| D2 | 2026-12-25 | Romanization source for names | official art, earlier patch, Hepburn | Official English names where they exist, else an earlier fan patch, else Hepburn without macrons. |
| D3 | 2026-12-25 | Credits | stay Japanese, translate | English. |
| D4 | 2026-12-25 | Abbreviations | engine work first (default), abbreviate | Not asked; the skill's default applies: engine work first. |
| D5 | 2026-12-25 | Graphics text left in Japanese | none (default), list | Translate all of it. The Japanese logo stays only if it has no official English version. |
| D6 | 2026-12-25 | Specs and plans | need approval, pre-approved | Pre-approved: keep going through every checkpoint. |
| D7 | 2026-12-25 | Existing saves or states | provide, none | None; build the debug tool. |
| D8 | 2026-12-25 | Review agent | agent:model:effort | `claude:claude-opus-5-6:high`, run with the skill's `review_agent.py`. |
| D9 | 2026-12-25 | Publishing | agent, owner | Owner only: no `gh release create`, no visibility change. The run ends at a verified release zip. |
| D10 | 2026-12-25 | Publish v1.0 | publish, hold | Publish: the user approved it after the human QA session was set up (no reports filed). Covers v1.0 only; D9 still holds for later releases. |
