# Product

## Platform

web

## Users

OpenRAG is cloned and self-hosted by any company that wants document chat and agents on its own infrastructure. Two audiences live inside one deployment:

- **People at that company** (app, port 3000): HR, legal, support, research and anyone who must trust an answer. They upload documents, ask questions, check the cited passage, and build agents that colleagues or the public can chat with.
- **The company's admins and the server operator** (admin portal, its own port): manage people and roles, agents, usage limits, feedback, guardrail events, settings, and, for the superuser, every company on the server.

## Product Purpose

Answers drawn from the company's own documents, with each claim cited to the passage it came from, running on infrastructure the company controls with the model provider it chooses. Success: a reader can verify any sentence in seconds, and an admin can see what the deployment holds and how it is used without asking the AI.

## Positioning

Self-hosted and provider-agnostic: files, passages and chats stay on the company's servers. Evidence sits beside every claim; agents have their own knowledge base, test and live modes, version history and sharing (private, invited, public with a key), plus guardrails and evaluations with a minimum score to deploy.

## Operating Context

Daily desk work in office light on laptops and large monitors, plus phones down to 320 px. Users read long answers and source passages, compare versions, and scan admin tables of counts, limits and events. Deployments are white-labelled by nobody yet: the product ships under the OpenRAG name.

## Capabilities and Constraints

- App: chats with uploaded documents, streaming answers with research steps, numbered citations with file/page/section, library, agents (builder, versions, quality/evaluations, guardrails, sharing, public page), settings, auth with email and Google/Microsoft/GitHub.
- Admin: overview counts, document counting tool, people, agents, usage, feedback, guardrails, settings, all companies (superuser).
- Stack: React 19 + Vite + TypeScript, radix-ui primitives, lucide icons, TanStack Query; admin imports the app's styles and UI components (`@openrag/frontend`). nginx with a strict CSP: no inlined data URIs, assets from the same origin only.

## Brand Commitments

- Name: OpenRAG.
- Brand colours (binding, from the owner): teal `#008080` and violet `#5C4BBA`. Teal is what you act on and what is live; violet marks what agents and the AI produce (agent identity, research steps, citations/evidence). No yellow highlighter.
- Light and dark themes, following the system with a manual choice.
- Voice: plain, specific. Buttons name their action; errors say what to do next.

## Evidence on Hand

README and `docs/screenshot.png`. No customer logos, testimonials or benchmarks: do not invent any.

## Product Principles

1. Evidence beside the claim: the link between a sentence and its passage is the product.
2. The company owns everything: never imply data leaves their servers beyond the configured model provider.
3. Tools disappear into the task: familiar patterns, dense where operators need density.
4. Numbers are answerable without the AI: admin data is exact, aligned and comparable.

## Accessibility & Inclusion

WCAG 2.1 AA contrast, keyboard access throughout, motion off under `prefers-reduced-motion`, no overflow at 320 px, touch targets at least 40 px on phones.
