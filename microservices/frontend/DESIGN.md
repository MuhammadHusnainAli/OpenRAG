---
name: OpenRAG
description: Self-hosted document chat and agents, signposted like a well-run museum so every sentence leads to its passage.
colors:
  ground: "#f6f9f9"
  surface: "#ffffff"
  ground-sunken: "#eef4f4"
  ground-hover: "#e6eeee"
  ground-selected: "#d3e8e7"
  hairline: "#d8e3e3"
  hairline-strong: "#7b9495"
  ink: "#102526"
  ink-muted: "#4c6465"
  teal: "#008080"
  teal-deep: "#006a6a"
  teal-text: "#006d6d"
  teal-tint: "#e0f1f0"
  violet: "#5c4bba"
  violet-deep: "#4a3b9e"
  violet-text: "#5443b0"
  violet-tint: "#efedfa"
  violet-line: "#cfc8f0"
  sign-ink: "#0c3a3b"
  sign-ink-hover: "#164b4c"
  sign-tile: "#1b5657"
  sign-text: "#dcecea"
  sign-muted: "#93bdba"
  sign-plate: "#ffffff"
  on-color: "#ffffff"
  danger: "#b42318"
  danger-tint: "#fdecea"
  warn: "#8a5800"
  warn-tint: "#fcf1d9"
typography:
  display:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.012em"
  headline:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.012em"
  title:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 700
    lineHeight: 1.25
  body:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.55
  answer:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.7
  document:
    fontFamily: "Source Serif 4 Variable, Georgia, serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 700
  caption:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 700
    letterSpacing: "0.02em"
  figure:
    fontFamily: "Atkinson Hyperlegible Next Variable, system-ui, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.02em"
    fontFeature: "tnum"
rounded:
  r-sm: "6px"
  r: "8px"
  r-lg: "14px"
  pill: "99px"
spacing:
  s1: "0.25rem"
  s2: "0.5rem"
  s3: "0.75rem"
  s4: "1rem"
  s5: "1.5rem"
  s6: "2rem"
  s7: "3rem"
components:
  button-primary:
    backgroundColor: "{colors.teal}"
    textColor: "{colors.on-color}"
    typography: "{typography.label}"
    rounded: "{rounded.r}"
    padding: "0 1rem"
    height: "2.375rem"
  button-primary-hover:
    backgroundColor: "{colors.teal-deep}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.r}"
    padding: "0 1rem"
    height: "2.375rem"
  button-secondary-hover:
    backgroundColor: "{colors.teal-tint}"
    textColor: "{colors.teal-text}"
  button-ghost:
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.r}"
    padding: "0 1rem"
    height: "2.375rem"
  button-ghost-hover:
    backgroundColor: "{colors.ground-hover}"
    textColor: "{colors.ink}"
  button-danger:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.danger}"
    rounded: "{rounded.r}"
    padding: "0 1rem"
    height: "2.375rem"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.r}"
    padding: "0.25rem 0.75rem"
    height: "2.375rem"
  sign-link:
    textColor: "{colors.sign-text}"
    typography: "{typography.body}"
    rounded: "{rounded.r}"
    padding: "0 0.5rem"
    height: "2.5rem"
  sign-link-hover:
    backgroundColor: "{colors.sign-ink-hover}"
    textColor: "{colors.on-color}"
  sign-link-active:
    backgroundColor: "{colors.sign-plate}"
    textColor: "{colors.sign-ink}"
  pictogram:
    backgroundColor: "{colors.teal-tint}"
    textColor: "{colors.teal-text}"
    rounded: "{rounded.r-sm}"
    size: "1.75rem"
  pictogram-agent:
    backgroundColor: "{colors.violet}"
    textColor: "{colors.on-color}"
    rounded: "{rounded.r-sm}"
    size: "1.75rem"
  cite-disc:
    backgroundColor: "{colors.violet}"
    textColor: "{colors.on-color}"
    typography: "{typography.caption}"
    rounded: "{rounded.pill}"
    height: "1.375rem"
  cite-disc-hover:
    backgroundColor: "{colors.violet-deep}"
  passage-active:
    backgroundColor: "{colors.violet-tint}"
    textColor: "{colors.ink}"
    typography: "{typography.document}"
    rounded: "{rounded.r}"
    padding: "0.75rem 1rem"
  composer:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.r-lg}"
    padding: "0.5rem"
  send:
    backgroundColor: "{colors.teal}"
    textColor: "{colors.on-color}"
    rounded: "{rounded.r}"
    size: "2.25rem"
  badge-good:
    backgroundColor: "{colors.teal-tint}"
    textColor: "{colors.teal-text}"
    typography: "{typography.caption}"
    rounded: "{rounded.pill}"
  stat:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.figure}"
    padding: "1.5rem 1rem"
  toast:
    backgroundColor: "{colors.sign-ink}"
    textColor: "{colors.sign-text}"
    rounded: "{rounded.r}"
---

# Design System: OpenRAG

## Overview

**Creative North Star: "The Wayfinding Museum"**

OpenRAG is signposted like a well-run museum. The colour of a zone tells you which area you are in, and numbered markers lead from a sentence to the exact passage it came from. Navigation lives on a deep teal-ink sign panel. The ground is a cool near-white, and surfaces are separated by hairlines, not shadows. Teal is on everything you can act on and everything that is live. Violet appears only where an agent or the AI has produced something: agent identity, research steps, and the citation discs that point into the evidence.

The reading path is the product. A reader asks a question and sees violet research steps. The answer arrives with violet numbered discs. Clicking a disc lights the matching sign row in the evidence panel, which shows the quoted passage in serif type with its file, page and section. Admins get the same signage in a denser register: ruled boards of centred figures, and hairline tables whose numbers are right-aligned on tabular figures, so an exact count can be read without asking the AI.

The system rejects the grey AI-chat shell with one stray accent, the yellow highlighter, and decorative gradients or glows. Both apps ship in light and dark. Dark follows the system unless the user picks a theme (`data-theme`).

**Key Characteristics:**
- Teal-ink sign panel rail, with a white plate for "you are here" and a pictogram tile on each destination.
- Two brand hues with fixed jobs: teal acts, violet marks the agent's work.
- Two typefaces with fixed voices: Atkinson Hyperlegible Next for the interface, Source Serif 4 for document text.
- Hairline cool borders, an 8px base radius, and shadows only on things that float.
- Tabular figures everywhere a number appears.

## Colors

A cool teal-grey world with two brand hues that never trade jobs.

### Primary
- **Exhibit Teal** (#008080): primary buttons, the send button, the active nav pictogram, focus rings, checked choices, the active tab underline, usage bars, the avatar, progress, and `accent-color` and `caret-color`. On a light ground, teal text uses **Teal Text** (#006d6d). Hover goes to **Teal Deep** (#006a6a). Tints for selected and positive states use **Teal Tint** (#e0f1f0).

### Secondary
- **Curator Violet** (#5c4bba): citation discs, agent pictogram tiles, research-step icons, the agent trace summary, the logo's marker dot, and the agent builder's test-chat bar (tinted). Hover goes to **Violet Deep** (#4a3b9e). Violet text uses #5443b0. An active evidence passage uses **Violet Tint** (#efedfa) inside a **Violet Line** (#cfc8f0) border.

### Neutral
- **Sign Ink** (#0c3a3b): the rail, toasts, and the auth page's sign panel. Its family: hover #164b4c, tiles #1b5657, text #dcecea, muted text #93bdba, and the white **Sign Plate** (#ffffff) for the active destination.
- **Cool Ground** (#f6f9f9): the page background. Sunken wells and table headers use #eef4f4. Hover is #e6eeee. Selected text and the user's chat bubble use #d3e8e7.
- **Hairline** (#d8e3e3): every border and rule. **Hairline Strong** (#7b9495) is for input and composer outlines, secondary button borders, and the scrollbar thumb.
- **Ink** (#102526) for text. **Ink Muted** (#4c6465) for secondary text, placeholders and table headers.
- **Status only:** danger #b42318 on #fdecea, warn #8a5800 on #fcf1d9. Positive status uses the teal tint pair.

Dark theme is the same set of tokens with new values: ground #0d1819, surface #132223, sign ink #082b2c, teal text #5ccbc5, violet raised to #6f5fd0 with text #b2a7f5, and danger #f2978d. The teal button fill stays #008080 with white text.

### Named Rules
**The Two Zones Rule.** Teal is what you act on and what is live. Violet is what an agent or the AI produced. A button is never violet. Agent identity, research steps and citations are never teal.

**The No Highlighter Rule.** Evidence is marked with violet tint and a violet line, never yellow. Yellow-orange (warn) means a warning and nothing else.

**The Sign Panel Rule.** The rail is the only dark field in the light theme. The active destination is a white plate whose pictogram turns solid teal. Agent pictograms stay solid violet in every state.

## Typography

**UI Font:** Atkinson Hyperlegible Next Variable (system-ui fallback), self-hosted through `@fontsource-variable`. Everything OpenRAG itself says, from labels to answers to figures, is set in it.
**Document Font:** Source Serif 4 Variable (Georgia fallback). Used only for words quoted from the user's documents: evidence passages and the auth specimen.
**Code:** the system monospace stack (ui-monospace, SF Mono, Menlo, Consolas).

### Hierarchy
- **Display** (700, 1.625rem, 1.25, -0.012em): page titles, empty-state and intro headings, the auth heading.
- **Headline** (700, 1.25rem): section headings inside a page (`.block > h2`), base `h1`.
- **Title** (700, 1.0625rem): bar titles, panel titles, the logo wordmark, headings inside answers.
- **Body** (400, 0.9375rem, 1.55): all interface text.
- **Answer** (400, 1rem, 1.7): AI answers (`.prose`), sized up for long reading.
- **Document** (Source Serif 4, 400, 0.9375rem, 1.6): quoted passages.
- **Label** (700, 0.8125rem): field labels, buttons at small size, steps, passage titles, hints.
- **Caption** (700, 0.75rem, 0.02em tracking, sentence case): table column headers, rail group headings, badges, citation numbers.
- **Figure** (700, 1.625rem, 1.15, -0.02em, tabular): stat values. Steps down to 1.25rem on phones.

### Named Rules
**The Two Voices Rule.** Words from the user's documents are serif. Words from OpenRAG are Atkinson. Never set an answer in serif or a quoted passage in sans, so the two can never be confused.

**The Tabular Truth Rule.** Every count, time, score and table number uses tabular figures (`.num`, `time`, `.cell-num`, `.stat dd`, `.cite`). Numeric columns are right-aligned. Stat figures are centred in their ruled cells.

## Layout

- **Shell:** a 16.5rem sign-panel rail plus fluid content (`100dvh`). Below 48rem the rail becomes an off-canvas drawer (`min(18rem, 86vw)`) with a scrim.
- **Chat:** a centred 46rem transcript column with the composer docked at the bottom centre, and a 24rem evidence panel on the right. Below 70rem, and always inside the agent builder, the panel turns into a sliding sheet.
- **Pages:** a 68rem max width with padding of 2rem/2rem/3rem. Narrow forms and settings use 42rem. Section blocks are separated by 3rem.
- **Builder:** a two-column split (form | test chat). It stacks below 56rem, and the chat then takes 80dvh.
- **Spacing rhythm:** a 4px-based scale (0.25, 0.5, 0.75, 1, 1.5, 2, 3 rem). The control height is 2.375rem, rising to 2.75rem on phones.
- **Breakpoints:** 70rem (panel to sheet), 62rem (filters reflow), 56rem (split and auth stack), 48rem (phone: drawer rail, 2-up stats, 40px+ targets, 16px composer text).
- Nothing may overflow at 320px. Long strings use `overflow-wrap: anywhere` or are truncated with an ellipsis.

## Elevation & Depth

Mostly flat, with tonal layering. Surfaces sit on the ground divided by 1px hairlines. Shadows are tinted with sign ink and appear only on elements that float above the page.

**Shadow Vocabulary**
- `--shadow-sm` (`0 1px 2px rgb(12 58 59 / 0.08)`): primary buttons and the composer.
- `--shadow` (`0 1px 2px rgb(12 58 59 / 0.06), 0 10px 28px rgb(12 58 59 / 0.12)`): dialogs, menus, toasts, sliding sheets, the scroll-to-end button, auth cards.
- Focus: a 2px solid teal outline at 2px offset. Inputs and the composer instead show a teal border plus a 3px teal halo at 22 to 25% opacity.
- Dark theme swaps both shadows to black at 0.4 to 0.5.

### Named Rules
**The Hairline First Rule.** Separate with a 1px hairline before reaching for a shadow. A resting card, table, board or panel never casts one.

## Shapes

Gently rounded and consistent. Small tiles and menu items use 6px. Controls, notices and the base radius use 8px. Boards, tables, the composer, dialogs and cards use 14px. Badges, citation discs, rank discs and usage bars are full pills. The user's chat bubble is 14px with its bottom-right corner tucked to 4px. Borders are always 1px. The only exceptions are the 2px dashed teal drop zone and the 2px active tab underline.

## Components

### Buttons
Every button names its action. Teal is reserved for the main action.
- **Primary:** teal fill, white 700 text, 8px radius, 2.375rem high, small shadow. Hover goes to teal deep.
- **Secondary:** white surface with a strong hairline border. Hover gives a teal border, teal text and teal tint.
- **Ghost:** no fill, muted text. Hover gives the hover-grey fill.
- **Danger:** white surface with a danger border and danger text. Hover gives the danger tint.
- **Shared states:** all buttons press down 1px when active and drop to 50% opacity when disabled. Small buttons are 2rem high. Icon buttons are 2.125rem square, rising to 2.5rem on phones.

### Inputs
White surface, strong hairline border, 8px radius, control height. Hover darkens the border to muted ink. Focus gives a teal border with a 3px teal halo. `aria-invalid` gives a danger border and halo. Field labels use the 700 label style. Errors are 600 danger text that says what to do next. Choice cards turn teal-bordered and teal-tinted when checked.

### Navigation (Sign Panel)
The teal-ink rail. Each destination row is 2.5rem high (2.75rem on phones) and leads with a 1.75rem pictogram tile on rail-tile. Hover gives the rail-hover fill with white text. The active row is a white plate with sign-ink text, and its pictogram turns solid teal. Agent pictograms are solid violet in every state. Group headings use the caption style in rail-muted.

### Citation Disc (Signature)
A 1.375rem violet pill with a white tabular number. On hover, or while its passage is open, it gains a double ring (2px surface, then 2px violet). A pending disc is hover-grey.

### Evidence Sign Row (Signature)
A sign row with the disc, the file name in bold, and a place line with a violet arrow giving page and section. Below it sits the quoted passage in Source Serif 4, clamped to 3 lines. When active, the passage expands into a violet-tint box with a violet-line border and full-ink text.

### Research Steps
A small list in muted ink. Each step leads with a violet icon, quotes are set in ink, and details are tabular and right-aligned. Failed steps turn danger red. The disclosure summary is teal, or violet when it belongs to an agent.

### Composer
A white box at 14px radius with a strong hairline and a small shadow. When focused it gets a teal border and halo. The send button is a 2.25rem teal square, faded to a teal tint when disabled.

### Stat Board and Tables
- **Stat board:** a single ruled board of 4 cells, 2-up on phones. Each figure is centred, with the value above its label.
- **Tables:** sit inside a 14px hairline board. Headers use the caption style on the sunken ground. Rows are hairline-ruled, and hovering a row gives a faint teal tint. Numbers are right-aligned and tabular. Proportional teal bars sit beside totals.

### Feedback
- **Badges:** pills with a leading dot (teal tint for good, warn, danger).
- **Notices:** tinted bands with a 30% border.
- **Toasts:** sign-ink with rail text, or danger red, rising in at 220ms.
- **Dialogs:** 30rem wide, 14px radius, full shadow. Used only for naming things and for confirming what cannot be undone.

## Do's and Don'ts

### Do:
- **Do** put teal (#008080) on every actionable control and live state, and violet (#5c4bba) only on agent identity, research steps and citation discs.
- **Do** take colours, sizes, spacing, radii and durations from `src/styles/tokens.css`. The dark theme is a second set of the same tokens.
- **Do** set quoted document text in Source Serif 4 and everything OpenRAG says in Atkinson Hyperlegible Next.
- **Do** use tabular figures for every number, right-align numeric columns, and centre stat figures in their cells.
- **Do** name the action on every button ("Delete chat", not "OK"), and write errors that say what to do next.
- **Do** keep dialogs for naming things and for confirming what cannot be undone. Everything else happens in place.
- **Do** use motion only to explain a change, at 140ms or 220ms on `cubic-bezier(0.16, 1, 0.3, 1)`, and switch it off under `prefers-reduced-motion`.
- **Do** keep every screen free of overflow at 320px, with touch targets of at least 40px on phones.

### Don't:
- **Don't** use yellow or any highlighter colour for evidence. Evidence is violet tint inside a violet line.
- **Don't** make a button, link or live state violet, or put teal on agent identity or citations.
- **Don't** add a third accent hue. Danger and warn are for status only.
- **Don't** put a shadow on resting cards, tables or panels. Separate them with a 1px hairline.
- **Don't** add uppercase eyebrows or kickers above headings. Small 700 captions are sentence case, and only for column headers, rail groups and badges.
- **Don't** add light surfaces to the rail. In the light theme it stays the only sign-ink field.
