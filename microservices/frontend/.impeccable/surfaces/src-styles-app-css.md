---
version: 1
slug: "src-styles-app-css"
primary_target: "src/styles/app.css"
related_targets: []
---

# Surface brief: OpenRAG app + admin portal (shared design system)

Scope: every screen of `microservices/frontend` (chat, agents, library, settings, auth, public agent page) and `microservices/admin-frontend` (overview, people, agents, usage, feedback, guardrails, settings, companies). Both import the same token/base/app CSS and UI components.
Mode: Operate.
Audience and job: see PRODUCT.md (people at a self-hosting company checking cited answers; their admins and the server operator).
Constraints: brand colours teal #008080 (act/live) and violet #5C4BBA (agents, AI work, citations/evidence); no yellow; light and dark following system; CSP forbids inline data URIs; keep all behaviour, copy and routes.

## Direction contract

THESIS: OpenRAG is signposted like a well-run museum: zone colour tells you which area you are in, and numbered markers lead from a sentence to the exact passage. Refuses the grey AI-chat shell with one stray accent.

OWN-WORLD: Deep teal-ink sign panel for navigation (#0c3a3b family, white active plate, pictogram tiles); cool near-white ground; teal #008080 on every actionable control and live state; violet #5C4BBA only on agent identity, research steps and citation discs; Atkinson Hyperlegible Next for all UI, Source Serif 4 for document text; 8px radii, hairline cool borders, tabular figures.

STORY: A reader asks, watches violet steps, reads an answer with violet numbered discs, clicks one and the matching sign row in the evidence panel lights with the quoted passage, page and section. An admin scans dense aligned tables and knows exact counts.

FIRST VIEWPORT: 264px teal-ink rail left (logo, New chat/Agents/Library plates, history, user); centred 720px chat column with composer docked bottom centre; 380px evidence panel right with sign rows. Primary action: composer send (teal).

FORM: Museum and airport wayfinding signage, position 5 of 7 grounded; seed:cd6df886474b7573. Raises: dense hairline admin tables with right-aligned tabular numbers (from japanese-high-density-web); proportional bars beside totals (from star atlas).

FINISH: "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
