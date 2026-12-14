# Known limitations and risks (Stage A prototype)

Read with `capability-matrix.md`, which labels every capability. Investor trust is worth more than
a staged appearance (spec "Truthfulness rules").

## What this prototype is not

- **Not in production.** It runs on one computer with synthetic data. No uptime, scale, load or
  regional testing has been done; nothing here supports a claim of commercial deployment.
- **No real outbound channels except local email.** Email goes to Mailpit on this computer.
  WhatsApp, SMS, LinkedIn and voice are SIMULATED: they record messages and contact no one.
- **No hosted AI model.** Answers are extractive from approved documents (local retrieval); the AI
  host speaks in text, not voice. Research uses synthetic local web pages, labelled simulated.
- **Prototype sign-in.** Local email and password; production identity (OIDC/MFA) is not built.
- **Tenant isolation is in application code.** An automated sweep calls every route as another
  tenant (path ids, list filters and generated request bodies) and checks nothing leaks or changes;
  generated bodies cannot reach every code path. There is no database row-level security and no
  penetration test.
- **Browser demos are screenshots.** Guests see a captioned screenshot after each action, not live
  video. The browser is a separate process with no credentials and an egress proxy, not a container.
- **Costs are estimates.** The usage ledger prices activity with a prototype rate card in INR; there
  is no invoice reconciliation, plan, payment or tax handling.
- **Remote guests are not yet proven.** Same-computer guests are tested on every run; same-Wi-Fi and
  internet joins are documented (`runbook.md` §4) but were not tested in this sprint. A web-only
  tunnel is not enough for the live room.
- **Not built:** contact forms, external meeting integrations (Zoom/Meet/Teams), avatar,
  subscriptions, privacy export/retention/deletion workflows (do-not-contact works), cloud regions.
- **Accessibility checks stop at the room door.** Main pages, booking, join and report pass
  automated checks (no serious issues), phone width and keyboard use; the live meeting room is not
  checked automatically.
- **Sessions hosted by the AI before this sprint's fix have no start time**, so they show "Did not
  start" and were not metered; `make reset-demo` clears them.
- **Funnel analytics are a current-stage snapshot**, not stage history: a lead that was qualified
  and later lost is not counted as qualified.

## Open minor issues (deferred)

From the P10 and P11 sprint reviews; none blocks the investor script.

- A demo URL with an invalid port makes publishing fail with a server error instead of a clear
  message.
- Blocked browser requests are written to the database one at a time and are not de-duplicated, so
  a page full of trackers floods the log.
- A browser "type into" caption shows the typed value (would show a fixture password).
- Report editing: saving only a note marks the outcome "corrected"; a note cannot be cleared; the
  follow-up date cannot be set in the page; edits after CRM approval are not sent.
- When a contact has several leads, the CRM update lands on an arbitrary one.
- A follow-up date sent without a timezone is stored in the database's timezone.
- Opening a report creates it, so a read-only role can trigger that (safe under concurrency).
- A guest who joins mid-step sees the step text but not the latest screenshot.
- When the AI host joins after the guests, its first chat notice can be missed (the room's fixed AI
  notice is still shown); seen once in E2E under load.

- The dashboard's "This month" card group mixes month figures with all-time lead counts (each card's
  details say which).
- Analytics and usage API dates sent without a timezone are read in the server's local time (the
  app always sends UTC).
- The capability matrix cites the WhatsApp dispatcher test as evidence for SMS, LinkedIn and voice
  too; the channel adapter tests are the closer evidence.
- `make investor-run` does not check its ports are free first; an interrupted run can leave a server
  that makes the next run fail at start-up.

Earlier sprints' deferred minors were reported at each sprint's merge; their working ledgers are not
kept in the repository.

## Stage A view of the risk register

| Risk (spec ID) | How the prototype addresses it | What remains |
|---|---|---|
| R-002 Prototype mistaken for production | Capability truth matrix in the app and docs; mode badges; synthetic-data labels | Keep labels current as features change |
| R-005 AI invents pricing/product claims | Answers only from approved sources with citations; abstains otherwise; outdated pricing marked | Evaluation at scale with a real model |
| R-006 Unlawful outbound communication | Opt-out blocks every later send; approvals for side effects; other channels simulated | Jurisdiction rules, counsel review |
| R-007 Cross-tenant data leakage | Tenant filter in queries; a sweep calling every route as another tenant; privacy regression test | Row-level security, pen test |
| R-008 Prompt injection triggers tool abuse | Fixed tool allowlist, deterministic policy, approvals | Red-team evaluation with a real model |
| R-010 Browser automation security | Isolated process, egress proxy (each hop, DNS pinned, WebRTC off), synthetic sample product, fallback to step text | Container isolation, remote sandbox pools |
| R-011 Local demo fails (laptop/network) | Runbook, status page, three-run check, recorded E2E video fallback | Test from the actual external network before each demo |
| R-013 Duplicate messages/bookings | Idempotency keys; race tests | Provider event reconciliation |
| R-014 Billing usage mismatch | Append-only ledger, one event per action key | Reconciliation with provider invoices |
| R-019 Budget/funding insufficient | ₹0 tooling; prototype first | Founder's funding plan |
| R-020 Local machine limits | Native services, no Docker; one browser per session | Hardware test with several sessions |
| R-001, R-018, R-021 Scope, demand, differentiation | Complete governed lifecycle demonstrable end to end | Customer discovery and design partners (founder) |
