# Capability truth matrix

Generated from `services/api/app/core/capabilities.py` by `make capability-matrix`. Do not edit by hand.

Labels: **LOCAL_REAL** real function on local infrastructure and data; **SANDBOX_REAL** real provider sandbox; **LIVE_PRODUCTION** production provider (none here); **SIMULATED** controlled local substitute that never contacts or charges a real provider; **PLANNED** not implemented; **DISABLED** built but switched off.

| ID | Capability | Status | Limitation in this prototype | Funded target | Evidence |
|---|---|---|---|---|---|
| F-001 | Multi-tenant workspaces | LOCAL_REAL | Tenant checks are in application code; no database row-level security yet. | Row-level security, regional cells | `services/api/tests/integration/test_tenants.py`<br>`services/api/tests/integration/test_route_sweep.py` |
| F-002 | Business configuration | LOCAL_REAL | Two synthetic businesses are seeded; no customer has configured one. | Fully working | `services/api/tests/integration/test_businesses.py`<br>`services/api/tests/integration/test_catalog.py` |
| F-003 | Agent builder | LOCAL_REAL | Fixed roles and tools; no custom tool authoring. | Permission-bound tools | `services/api/tests/integration/test_agents.py`<br>`services/api/tests/integration/test_grants.py` |
| F-004 | Knowledge engine | LOCAL_REAL | Local keyword/embedding search on uploaded files; answers are extractive, no hosted language model. | Source rights and freshness at scale | `services/api/tests/integration/test_knowledge_search.py`<br>`services/api/tests/integration/test_knowledge_lifecycle.py` |
| F-005 | Lead import | LOCAL_REAL | CSV only; no CRM or data-provider connectors. | All six connector classes | `services/api/tests/integration/test_lead_imports.py` |
| F-006 | Sales intelligence | LOCAL_REAL | Research uses synthetic local web pages, labelled simulated in the evidence; scoring rules are configurable. | Signals and enrichment at scale | `services/api/tests/integration/test_qualification.py`<br>`services/api/tests/integration/test_research.py` |
| F-007 | CRM | LOCAL_REAL | Built-in CRM only; no external CRM sync. | Customisation, audit, external sync | `services/api/tests/integration/test_crm_leads.py` |
| F-008 | Email | LOCAL_REAL | Local test email: delivered to Mailpit on this computer, never to real inboxes. | Deliverability and consent controls | `services/api/tests/integration/test_mailpit_send.py` |
| F-009 | Website chat | LOCAL_REAL | Runs on the local site; not installed on any customer website. | Customer site install and scaling | `services/api/tests/integration/test_webchat.py` |
| F-010 | Contact forms | PLANNED | Not built in Stage A. | Approved form connectors with anti-abuse | — |
| F-011 | WhatsApp | SIMULATED | Simulated WhatsApp: messages are recorded locally, nothing is sent. | Official platform integration | `services/api/tests/integration/test_dispatcher.py` |
| F-012 | SMS | SIMULATED | Simulated SMS: messages are recorded locally, nothing is sent. | Registered, compliant provider paths | `services/api/tests/integration/test_dispatcher.py` |
| F-013 | LinkedIn | SIMULATED | Simulated LinkedIn: no account is contacted; no scraping. | Approved partner integration only | `services/api/tests/integration/test_dispatcher.py` |
| F-014 | Voice | SIMULATED | No calls are made; the AI demo host speaks in text only. | Production telephony and realtime voice | `services/api/tests/integration/test_dispatcher.py` |
| F-015 | Scheduling | LOCAL_REAL | Local calendar only; no Google or Microsoft calendar sync. | Calendar adapters with double-booking controls | `services/api/tests/integration/test_availability_api.py`<br>`services/api/tests/integration/test_public_booking.py` |
| F-016 | Own meeting room | LOCAL_REAL | Local LiveKit server; guests outside this network need the documented tunnel setup. No load or region testing. | Production realtime deployment | `services/api/tests/integration/test_room_tokens.py`<br>`apps/web/e2e/meeting.spec.ts` |
| F-017 | External meeting integration | PLANNED | No Zoom, Meet or Teams integration. | Sandbox-tested adapters | — |
| F-018 | Demo Studio | LOCAL_REAL | Text and slide steps plus browser actions; no video or voice narration. | Production scheduling and media | `services/api/tests/integration/test_demos_api.py`<br>`services/api/tests/integration/test_demo_publish.py`<br>`apps/web/e2e/demo-studio.spec.ts` |
| F-019 | Browser demo | LOCAL_REAL | Local isolated Chromium; guests see a screenshot after each action, not live video. Process isolation, not container isolation. | Remote sandbox pools | `services/api/tests/integration/test_browser_egress.py`<br>`services/api/tests/integration/test_host_real_browser.py`<br>`apps/web/e2e/browser-demo.spec.ts` |
| F-020 | Media/presentation demos | LOCAL_REAL | Uploaded images on local storage. | Scaled storage and streaming | `services/api/tests/integration/test_demos_api.py` |
| F-021 | Avatar | PLANNED | No avatar; the AI host is shown as a labelled tile. | Live vendor integration | — |
| F-022 | Usage ledger | LOCAL_REAL | Prototype rate card estimates; not reconciled with any provider invoice. | Reconciliation, invoicing and payment | `services/api/tests/integration/test_usage_ledger.py`<br>`services/api/tests/integration/test_usage_summary.py` |
| F-023 | Subscription | PLANNED | No plans, payments or taxes. | Payment provider and taxes | — |
| F-024 | Analytics | LOCAL_REAL | Computed on request from local records; current-stage snapshot for the funnel. | Warehouse and enterprise analytics | `services/api/tests/integration/test_analytics.py` |
| F-025 | Governance | LOCAL_REAL | Policy engine and approvals work; policy administration screens are minimal. | Full policy administration | `services/api/tests/integration/test_governance.py`<br>`services/api/tests/integration/test_approvals.py` |
| F-026 | Privacy workflows | PLANNED | Suppression (do-not-contact) works; export, retention and deletion workflows are not built. | Jurisdiction-complete workflows validated by counsel | — |
| F-027 | Global cloud | PLANNED | Runs on one computer. | Regional cells and disaster recovery | — |
| F-028 | Enterprise security assurance | LOCAL_REAL | Controls and test evidence only. No audit or certification. | Independent audits if pursued | `services/api/tests/integration/test_route_sweep.py`<br>`services/api/tests/integration/test_privacy_regression.py`<br>`services/api/tests/integration/test_browser_egress.py` |

Totals: LOCAL_REAL 18, SIMULATED 4, PLANNED 6
