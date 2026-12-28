# Design notes

**Subject.** People who must be able to trust an answer: HR, legal, support, research. They read, ask, and check.
(Assumption: written from the README, no user interviews were held.)

**Idea.** Evidence beside the claim. Every design decision serves the link between a sentence and the passage it came from.

**Rules**

- Yellow (`--mark`) means evidence and nothing else. Never use it for warnings, badges or decoration.
- Green (`--accent`) means something you can act on, or that is live.
- Document text is set in Source Serif 4, everything OpenRAG says in Hanken Grotesk, so the two can't be confused.
- Colours, sizes, spacing, radii and durations come from `src/styles/tokens.css`. The dark theme is a second set of the same tokens.
- Buttons name their action ("Delete chat", not "OK"). Errors say what to do next.
- Dialogs are for naming things and for confirming what can't be undone. Everything else happens in place.
- Motion only explains a change (140 or 220 ms) and is off under `prefers-reduced-motion`.
- Nothing may overflow at 320 px, and touch targets are at least 40 px on phones.
