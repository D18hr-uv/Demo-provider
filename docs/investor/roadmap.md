# Roadmap after the Stage A prototype

From the project compendium's milestones and release trains. Stage A (this repository) delivers
milestones M0–M7 on local infrastructure; everything after M7 needs funding and a team.

## Where Stage A stands

| Milestone | Scope | Status here |
|---|---|---|
| M0 Baseline | Docs, UX direction, repo, test plan | Done |
| M1 Local foundation | Workspaces and business profiles | Done |
| M2 Business/knowledge | Products, source-grounded answers, abstention | Done |
| M3 Lead/CRM | Import, research, explainable qualification, CRM | Done (CSV import only) |
| M4 Governed agent workflow | Agent runs, deterministic permissions, audit | Done |
| M5 Local communication | Mailpit, website chat, inbound reply | Done (other channels simulated) |
| M6 Demo Studio | Demo hosting, session, report; external-network test | Done locally; external-network join documented, not yet tested (`runbook.md` §4) |
| M7 Investor prototype | Usage/analytics, repeatable demo, docs/video | Done: `make investor-run` 3/3; video is the E2E recording |

## Funded stages (from the compendium)

| Milestone | Scope | Release train |
|---|---|---|
| M8 Production foundation | CI/CD, cloud, security, managed stateful services | A — Production foundation (sprints 1–6) |
| M9 Production modules | Core SaaS, knowledge, lead intelligence, CRM, communication, scheduling, realtime, demo | B–E (sprints 7–31) |
| M10 Security/compliance readiness | Pen test, data rights, vendor and legal sign-offs | F and cross-cutting |
| M11 Launch candidate | UAT, load/recovery, support, billing reconciliation | F — Billing, analytics, enterprise readiness (sprints 32–36) |
| M12 Market activation | First market and channel cohorts | After F |

Key production work the prototype deliberately leaves out (see `capability-matrix.md`): database
row-level security, real WhatsApp/SMS/LinkedIn/voice providers, external CRM and calendar sync,
contact forms, avatar, subscription billing and payments, privacy export/retention/deletion
workflows, container-isolated browser pools, cloud regions and disaster recovery, production
identity (OIDC/MFA), independent security audit.

## Founder to supply

These come from the founder, not from this repository, and are intentionally left blank rather than
invented:

- Use of funds and the bottom-up budget.
- Team plan and hiring timeline.
- Customer problem interviews and design-partner evidence (only actual evidence).
- Target market order and pricing validation.
