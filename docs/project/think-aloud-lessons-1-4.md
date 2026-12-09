# Think-aloud test — lessons 1–4

Protocol for a five-person learnability session (roadmap **N7**). This is a product check, not a research study.

## Goal

Record how long it takes a new learner to get a first working program, and which errors they hit first, on lessons 1–4:

1. [First program](/learn/first-program)
2. [Values and variables](/learn/values-and-variables)
3. [Making decisions](/learn/making-decisions)
4. [Repeating things](/learn/repeating-things)

Use the results to order follow-up work (inference, optional semicolons, staged levels, …).

## Participants

- **n = 5** people who have not used Echo before
- Mix of backgrounds if possible (no programming / some Python / other language)
- Do **not** recruit maintainers or people who already read the Echo docs

## Setup (before each session)

1. Install Echo (`pipx install echolang` or from a clone) so `elang --version` works.
2. Open the docs home and the four lesson pages (or the [playground](/playground.html)).
3. Confirm the default prelude: `elang builtins --count` shows the **core** count (not the full dual-path list). Peeled names need `import … from "std/…"`.
4. Prepare a timer, a notes sheet (template below), and screen recording if the participant agrees.
5. Tell them they may use docs and the playground, but not ask you how to fix errors until they say they are stuck.

## Facilitator script

1. “We’re testing the language and the lessons, not you. Think out loud while you work.”
2. “Start with Lesson 1. Try to finish the ‘try it’ / exercises through Lesson 4. Stop after 45 minutes even if you are not done.”
3. Do not hint unless they ask. If they ask, note the question, then give the smallest useful nudge.
4. After the session: 3-minute debrief — “What felt hardest? What would you change first?”

## What to record

| Field | Notes |
| --- | --- |
| Participant id | P1…P5 (no real names in shared notes) |
| Background | none / some Python / other |
| Time to first successful `say(...)` run | minutes:seconds |
| Lesson furthest completed | 1–4 |
| First three errors | exact message / code if shown; what they typed; how they recovered |
| Wrong or confusing hints? | quote the hint |
| Semicolon / type annotation friction? | yes/no + example |
| Prelude / import confusion? | yes/no + example |
| Debrief quotes | short |

### Per-error log (copy as needed)

```text
Error #:
What they typed:
Message / code:
Hint shown:
Recovery (fixed alone / asked / gave up):
Time spent on this error:
```

## Success criteria for the session set

After five sessions, write a one-page summary answering:

1. Median time to first working program
2. Top three error classes across all participants
3. Whether any diagnostic was **wrong** or pointed at the wrong place
4. Whether lessons 1–4 are enough for a 45-minute first hour
5. Recommended order for the next roadmap items (X1–X3, X4, …)

## After the sessions

- File findings as issues or a short note under `docs/project/` (do not invent stats).
- Prefer fixing wrong/misleading diagnostics before adding new language sugar.
- Re-run a lighter 2-person pass after large diagnostic or prelude changes.
