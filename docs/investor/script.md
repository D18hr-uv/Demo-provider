# The 10-minute investor script

The spec's investor script ("Investor demo", minutes 0–10), as it runs on this prototype. Every step
below is automated in `apps/web/e2e/investor.spec.ts`; `make investor-run` runs it three times in a
row from a clean reset (latest result: `docs/investor/evidence/run-summary.md`).

Sign in as `founder@example.test` / `local-demo-password` after `make reset-demo`. Both businesses are
**synthetic seed data**; every screen that shows a number says so.

| Minute | Show | Where | What to say, truthfully |
|---|---|---|---|
| 0–1 | Two businesses — Northstar Flow (software) and BrightPath Academy (education) — configured without code | Tenant switcher, **Business** | "Same platform, two business types, set up through configuration." |
| 1–2 | Ask "How long does a typical rollout take?" → answer with a cited source. Ask "Can it fly a helicopter?" → "Not enough evidence" | **Knowledge** | "Answers come only from approved documents, with the source shown. When it does not know, it says so." Answers are extractive (local retrieval), not a hosted language model. |
| 2–3 | A seeded lead: provenance, research evidence, score breakdown with confidence and next action | **Leads** → a qualified lead | "Every score explains itself." Research pages are synthetic local pages and are labelled simulated. |
| 3–4 | An agent's email waiting for approval → **Approve** → decision recorded. Later, a contact who replied STOP: any further message is refused with a reason | **Approvals**, then the lead's email thread | "Nothing with a side effect happens without policy and, where required, a person." |
| 4–5 | Write and send an email → it arrives in Mailpit → simulate a reply → the CRM shows "Reply received (interested)". WhatsApp, SMS, LinkedIn and voice are shown as **SIMULATED** | Lead → **Email**; Mailpit at http://localhost:8025 | Say "**local test email**". Say "**simulated WhatsApp/SMS/LinkedIn**". |
| 5–7 | Demo Studio: the published demo and its booking link. A guest books and joins from a second browser: the AI host discloses itself, walks through the sample product (screenshot after each action), answers a grounded question. A co-host sees **Take over from the AI** | **Demo Studio**; the join link in a private window or second device | "The meeting runs on our own LiveKit server on this computer." Guests see screenshots after each action, not live video. |
| 7–8 | End the session → report: attendance, sections, browser actions, questions and answers, outcome, usage → **Add to the lead's timeline** | Session → **Open report** | The outcome is generated from recorded events and marked as such until a person corrects it. |
| 8–9 | Usage by feature with provider mode, prototype rate card, provider cost vs customer charge; the capability truth matrix and live environment status | **Usage**, **Status**, **Analytics** | "Cost figures are prototype rate-card estimates, not invoices. This page lists what is real, simulated or planned." |
| 9–10 | Architecture, roadmap, limitations | `docs/investor/architecture.md`, `roadmap.md`, `limitations.md` | Use of funds, budget and customer evidence come from the founder; nothing here invents them. |

## Never say

- That anything is in production, at scale, certified, or used by paying customers.
- That a simulated channel contacted anyone or that local email reached a real inbox.
- That seeded numbers are customer results.

If anything fails live, follow "Failure fallback" in `runbook.md`.
