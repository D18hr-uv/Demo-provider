# Architecture (Stage A prototype)

One repository, running on one computer with open-source services. Everything below exists in the
code today; production targets are in `roadmap.md`, readiness labels in `capability-matrix.md`.

## Processes

```mermaid
flowchart LR
  subgraph Browser
    W[Web app<br>Next.js 16 / React 19]
    G[Guest browser<br>booking, lobby, room]
  end
  W -- "/api/v1 (proxied)" --> API
  G -- "/api/v1/public" --> API
  G -- WebRTC --> LK[LiveKit server<br>local, :7880]
  API[API<br>FastAPI, :8000] --> PG[(Postgres 18)]
  API -- SMTP --> MP[Mailpit<br>local test inbox]
  WK[Background worker<br>agent runs, knowledge jobs] --> PG
  WK -- SMTP --> MP
  HW[AI host worker<br>one per demo room] --> PG
  HW -- "joins as a participant" --> LK
  HW -- "drives" --> CH[Isolated Chromium<br>one per session]
  CH -- "every connection" --> EP[Egress proxy<br>allowlist, public IPs only]
  EP --> SP[Sample product<br>synthetic, :8300]
  API --> FS[(Local file storage<br>documents, slides, screenshots)]
```

- **API** — every business rule, tenant check and permission check. Tenant scope comes from the
  signed-in membership and the `X-Tenant-ID` header, and queries filter by tenant.
  `tests/integration/test_route_sweep.py` checks every route in the API schema for sign-in, and
  calls every route as a second tenant (ids, list filters and generated request bodies pointing at
  the first tenant's records) to check nothing of the first tenant is returned or changed. Generated
  bodies are a heuristic: a write that only runs with very specific input may not be exercised.
- **Background worker** — runs agents step by step under the policy engine, sends queued messages,
  processes uploaded knowledge; recovers unfinished work after a crash.
- **AI host worker** — claims due demo sessions, joins the LiveKit room as the labelled AI host,
  presents steps, answers questions only from approved knowledge, runs browser actions and hands
  control to a person on request.
- **Isolated browser** — a fresh Chromium per session, no credentials in its environment, all
  traffic through an egress proxy that resolves each name once and connects only to vetted public
  addresses or the sample product.

## API modules (`services/api/app/modules`)

| Area | Modules | What they own |
|---|---|---|
| Identity and tenants | `identity`, `tenants` | Prototype sign-in, sessions, memberships, roles → permissions |
| Business setup | `businesses`, `catalog` | Business profiles, products, approved claims, price facts |
| Knowledge | `knowledge` | Upload, parse, chunk, approve, search with citations, abstention |
| Leads and CRM | `lead_imports`, `crm`, `research`, `qualification` | CSV import with dedupe, contacts/companies/leads, pipeline, research evidence, explainable scores, ICP versions |
| Agents and governance | `agents`, `tools`, `orchestration`, `governance` | Agent versions, tool grants, the run loop, deterministic policy decisions, approvals, emergency stop |
| Communication | `conversations` (+ `app/adapters/channels.py`) | Email via Mailpit, website chat, inbound replies, opt-out; WhatsApp/SMS/LinkedIn/voice simulated |
| Scheduling and demos | `scheduling`, `demos` | Availability, booking links, Demo Studio, sessions, invites, reports, metering |
| Meeting | `meeting` | LiveKit room tokens, AI host engine, takeover, browser and egress proxy |
| Usage and analytics | `usage`, `analytics` | Usage ledger and rate card; funnel and demo metrics with definitions |

## Data flow of a demo

1. A prospect books through a public link → booking + contact + session (`scheduled`).
2. The scheduler moves it to `preparing` / `waiting`; guests enter the lobby after accepting the AI
   notice.
3. The host worker claims it (`live`), discloses itself, presents each step; browser actions run in
   the isolated Chromium and guests receive a captioned screenshot after each one.
4. Questions are answered from approved sources with citations, or the host says it does not know.
5. The session ends (`completed`); usage is metered once; the report is built from recorded events;
   the owner corrects it and approves the CRM activity and follow-up task.

## Quality evidence

- API: pytest (unit + integration on Postgres), ruff, mypy. Web: vitest, ESLint, TypeScript.
- Browser E2E (Playwright): every journey, plus the investor script and accessibility checks.
- `make investor-run`: the investor script three times from clean resets
  (`evidence/run-summary.md`).
