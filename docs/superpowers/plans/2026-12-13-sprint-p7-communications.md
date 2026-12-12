# Sprint P7 — Local Communications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Real email leaves the app into Mailpit, prospect replies update the conversation and CRM timeline, an opt-out blocks every pending and future send, a working website chat widget answers from approved knowledge with handoff, and WhatsApp/SMS/LinkedIn/voice exist as explicitly labelled SIMULATED adapters.

**Architecture:** New module `app/modules/conversations/` (conversations, messages, communication attempts, suppression, inbound webhooks, web chat) plus `app/adapters/channels.py` (adapter contract, Mailpit SMTP adapter, simulated adapters). Every outbound message is a `messages` row + a `communication_attempts` row + a `message.send` task written in one transaction; the existing P6 worker dispatches it **outside** any DB transaction (worker contract: re-check suppression/cancellation first, deterministic Message-ID as idempotency key, reconcile an unknown outcome against Mailpit before resending). Agent `email.send` stops being SIMULATED: its executor queues a message through the same pipeline.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Postgres 18, smtplib + Mailpit (Homebrew/local, SMTP :1025, API :8025), Next.js 16 / React 19, Playwright.

**Spec:** `docs/reference/compendium.txt` — P7 tasks (lines 5061–5076, 5262–5272), FR-COM-001…007, FR-COM-EMAIL-001, FR-COM-WEBCHAT-001 (1380–1393), journeys J-03/J-05 (1622–1671), worker contract (2343–2352), reply handling (2473–2486), data model (2713–2750), API (3102–3112), UX-016/017 and message-approval acceptance (3396–3398, 3450–3458, 3610–3617).

## Global Constraints

- Provider modes shown verbatim: `LIVE`, `SANDBOX`, `SIMULATED`, `LOCAL` (FR-COM-002). Mailpit email and web chat are `LOCAL`; WhatsApp, SMS, LinkedIn, voice are `SIMULATED`. "Never hide whether an action is LIVE, SANDBOX, SIMULATED or LOCAL."
- "Never hold DB transaction while calling external API" — SMTP happens between two transactions.
- "Before side effect, re-check cancellation, suppression, approval expiry and current policy." "Approval of a draft does not bypass a later opt-out."
- Inbound: "Authenticate webhook/provider event. Deduplicate by provider event ID. Resolve tenant through trusted integration mapping … If ambiguous, create reconciliation/manual queue; do not merge across tenants. Process opt-out/complaint before normal agent response. Cancel conflicting queued follow-ups."
- Suppression keeps "minimal data needed to prevent re-contact": store a sha256 match key, never the raw address.
- Web chat: "AI disclosure, privacy notice and handoff"; "AI notice, abuse limits, handoff, retention".
- Status distinguishes queued / submitted / delivered.
- Show opt-out/suppression state clearly to authorised roles. Avoid colour as the only status indicator.
- Envelope `{data, meta}`, `AppError`, composite tenant FKs, `op.f()` for check names, append-only tables get an UPDATE trigger, ruff/mypy/eslint/prettier clean.

## Review Focus

1. Opt-out arrives while a send is already claimed by the worker → the dispatcher's pre-send re-check must stop it (test in Task 4).
2. Worker dies after SMTP accepted but before recording → retry must find the message in Mailpit and not send twice (Task 4).
3. Reply whose `In-Reply-To` belongs to tenant A but whose reply token names tenant B → unmatched, nothing written to either tenant (Task 6).
4. Same webhook event delivered twice / replayed after 5 minutes → processed once / rejected (Task 6).
5. Public chat flooding (long text, many messages, many sessions) → 422/429, never 500 (Task 7).

---

### Task 1: Conversation, message, attempt, suppression, webhook and chat schema (P7-01)

**Files:**
- Create: `services/api/app/modules/conversations/__init__.py`, `models.py`
- Create: migrations `0019_p7_conversations.py` (conversations, messages, communication_attempts; activities actor check gains `contact`, `visitor`), `0020_p7_suppression.py` (suppression_records + UPDATE/DELETE-blocking trigger, webhook_events), `0021_p7_chat.py` (chat_widgets)
- Modify: `app/db/models.py` (import models), `app/core/permissions.py`, `tests/conftest.py` (APP_TABLES), `app/modules/crm/models.py` (actor check)
- Test: `tests/integration/test_conversation_schema.py`

**Interfaces — Produces:**
- `Conversation(tenant_id, lead_id?, contact_id?, business_id?, channel, status, handling, subject?, reply_token, visitor_token_hash?, visitor_label?, assigned_agent_id?, last_message_at)`. channel ∈ `email, webchat, whatsapp, sms, linkedin, voice`; status ∈ `open, replied, needs_human, closed`; handling ∈ `agent, human`. Partial unique `(tenant_id, lead_id, channel) WHERE lead_id IS NOT NULL`. `reply_token` unique (random urlsafe, 16 bytes).
- `Message(tenant_id, conversation_id, direction in|out, sender_type human|agent|contact|visitor|system, sender_id?, run_id?, subject?, body, status, provider_mode, provider_ref?, error_code?, policy_json, sent_at?, delivered_at?)`. status ∈ `queued, submitting, submitted, delivered, simulated, received, failed, cancelled`.
- `CommunicationAttempt(tenant_id, message_id unique, conversation_id, provider_mode, idempotency_key unique per tenant, status queued|submitting|submitted|failed|cancelled, provider_ref?, error_code?, tries)`.
- `SuppressionRecord(tenant_id, subject_match_key, channel ('all' or a channel), reason opt_out|objection|complaint|bounce|manual, source reply|api|chat, contact_id?, actor_user_id?, created_at)` unique `(tenant_id, subject_match_key, channel)`; append-only (UPDATE trigger).
- `WebhookEvent(provider, event_id, received_at, verified, status processed|duplicate|unmatched|rejected, tenant_id?, conversation_id?, detail_json)` unique `(provider, event_id)`.
- `ChatWidget(tenant_id, business_id unique, widget_key unique, enabled, retention_days=30)`.
- Permissions: `conversation.read` ALL_ROLES; `conversation.send` owner/admin/sales_manager/sales_member; `suppression.read` + `suppression.manage` owner/admin/sales_manager; `chat.configure` MANAGERS.

- [ ] **Step 1: failing tests** — `test_conversation_unique_per_lead_channel` (2nd insert same lead+channel → IntegrityError), `test_suppression_is_append_only` (UPDATE raises), `test_webhook_event_unique_per_provider` , `test_message_tenant_fk_rejects_cross_tenant_conversation`, `test_activity_accepts_contact_actor`.
- [ ] **Step 2:** run `uv run pytest tests/integration/test_conversation_schema.py -q` → FAIL (import error).
- [ ] **Step 3:** models + migrations (`alembic revision --autogenerate --rev-id 0019…`, then hand-add triggers/checks with `op.f()`).
- [ ] **Step 4:** tests pass; `uv run alembic check` clean.
- [ ] **Step 5:** commit `P7: conversation, message, suppression and chat schema`.

### Task 2: Channel adapters — Mailpit SMTP + simulated (P7-02, P7-08)

**Files:**
- Create: `services/api/app/adapters/__init__.py`, `app/adapters/channels.py`
- Modify: `app/core/config.py` (`smtp_host="localhost"`, `smtp_port=1025`, `mailpit_api_url="http://localhost:8025"`, `mail_from_address="outreach@aisw.local"`, `reply_domain="replies.aisw.local"`, `webhook_secret="local-dev-webhook-secret"`), `.env.example`
- Test: `tests/unit/test_channel_adapters.py`, `tests/integration/test_mailpit_adapter.py`

**Interfaces — Produces:**
- `CHANNEL_MODES: dict[str, str]` = `{"email": "LOCAL", "webchat": "LOCAL", "whatsapp": "SIMULATED", "sms": "SIMULATED", "linkedin": "SIMULATED", "voice": "SIMULATED"}`.
- `@dataclass OutboundMessage(channel, to, subject, body, message_id, from_name, reply_to, unsubscribe)`.
- `@dataclass ProviderResult(status: "submitted"|"delivered"|"simulated", provider_ref: str)`.
- `class AdapterError(Exception)`.
- `class ChannelAdapter(Protocol)`: `mode: str`; `send(msg) -> ProviderResult`; `find(message_id) -> bool`.
- `SmtpEmailAdapter(host, port, api_url)`: sends via `smtplib.SMTP` with headers `Message-ID`, `Reply-To`, `List-Unsubscribe: <mailto:{reply_to}?subject=unsubscribe>`, `X-AISW-Provider-Mode: LOCAL`; `find` queries `GET {api}/api/v1/search?query=message-id:"<id>"` (urllib, 5 s timeout). Connection errors → `AdapterError`.
- `SimulatedAdapter(channel)`: never touches the network; `send` → `ProviderResult("simulated", f"sim-{channel}-{message_id}")`.
- `adapter_for(channel, settings) -> ChannelAdapter`; `message_id_for(attempt_id, domain) -> str` = `<{attempt_id}@{domain}>`.

- [ ] **Step 1: failing tests** — unit: `test_simulated_adapter_never_uses_network`, `test_channel_modes_are_explicit` (every channel has one of the four modes; only email/webchat LOCAL), `test_smtp_adapter_unreachable_raises_adapter_error` (port 1). Integration (real Mailpit): `test_email_reaches_mailpit_and_is_findable` (send with unique Message-ID → `find` True; unknown id → False).
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** PASS. **Step 5:** commit `P7: Mailpit SMTP and simulated channel adapters`.

### Task 3: Suppression and cancellation (P7-07)

**Files:**
- Create: `app/modules/conversations/suppression.py`
- Test: `tests/unit/test_suppression_keys.py`, `tests/integration/test_suppression.py`

**Interfaces — Produces:**
- `match_key(address: str) -> str` (sha256 of `address.strip().lower()`, phone already E.164).
- `contact_keys(contact) -> list[str]` (email, phone, and `contact:{id}`).
- `is_suppressed(db, tenant_id, channel, keys) -> bool` (record with channel = channel or `all`).
- `suppress_contact(db, tenant_id, contact, reason, source, actor_user_id=None, lead_ids=...) -> int` — writes channel `all` records for every key (idempotent: `ON CONFLICT DO NOTHING`), then `cancel_outbound(...)`, cancels pending `email.send` approvals on runs for the contact's leads (status `cancelled`), records CRM activity `contact.opted_out` on each lead. Returns records written.
- `suppress_address(db, tenant_id, address, channel, reason, source, actor_user_id)` for an address with no contact.
- `cancel_outbound(db, tenant_id, conversation_ids, reason, only_agent=False) -> int` — queued messages + attempts → `cancelled`, error_code = reason, queued `message.send` tasks cancelled.

- [ ] **Step 1: failing tests** — `test_match_key_normalises_case_and_space`; integration: `test_suppress_contact_is_idempotent`, `test_opt_out_cancels_queued_sends` (queued message → cancelled, attempt cancelled, task cancelled), `test_opt_out_cancels_pending_email_approval`, `test_is_suppressed_channel_scope` (email-only record doesn't block sms; `all` blocks every channel), `test_suppression_is_tenant_scoped`.
- [ ] **Steps 2–5:** FAIL → implement → PASS → commit `P7: suppression records and send cancellation`.

### Task 4: Composer, governed send and dispatcher (P7-03, P7-04)

**Files:**
- Create: `app/modules/conversations/policy.py`, `templates.py`, `service.py`, `dispatcher.py`, `schemas.py`, `routes.py`
- Modify: `app/api.py` (router), `app/modules/orchestration/worker.py` (`message.send` tasks)
- Test: `tests/unit/test_send_policy.py`, `tests/unit/test_email_template.py`, `tests/integration/test_conversations_api.py`, `tests/integration/test_dispatcher.py`, `tests/integration/test_mailpit_send.py`

**Interfaces — Produces:**
- `policy.SEND_POLICY_VERSION = "comms-2026.12-p7"`; `SendInputs(channel, mode, has_address, suppressed, emergency_stop, sender_type)`; `evaluate_send(i) -> SendDecision(outcome ALLOW|DENY, reason_codes, policy_version)`. DENY order: `MISSING_ADDRESS`, `SUPPRESSED`, `KILL_SWITCH` (agent senders only), `UNSUPPORTED_CHANNEL`. Human senders → ALLOW (the sender is a person with `conversation.send`; agents use the P6 approval gate).
- `templates.render_email(business_name, contact_name, subject, body, sender_name) -> EmailDraft(subject, text)`: greeting `Hi {first name},`, body, sign-off `— {sender_name}, {business_name}`, footer `You received this because … Reply STOP to opt out.` Fixed footer string `OPT_OUT_FOOTER`.
- `service.open_conversation(db, ctx, lead_id, channel) -> Conversation` (get-or-create), `list_conversations(db, tenant, status?, channel?, lead_id?)`, `conversation_out`, `list_messages`, `preview(db, ctx, conv_id, subject, body) -> PreviewOut(mode, to, subject, text, policy)`, `request_send(db, tenant_id, conv, sender_type, sender_id, subject, body, run_id=None) -> Message` (evaluates policy, stores `policy_json`; DENY → `AppError("SEND_BLOCKED", …, 422, reason codes)`; ALLOW on LOCAL email / SIMULATED channels → message+attempt `queued` + `tasks.enqueue(db, tenant, "message.send", attempt.id)`; webchat human reply → delivered in-transaction), `set_handling(db, ctx, conv_id, handling)`.
- `dispatcher.SEND_TASK = "message.send"`; `dispatch(engine, attempt_id, adapter_factory=adapter_for) -> str` — Tx1 (lock attempt→message): terminal → return; re-check suppression, agent-sender emergency stop, message cancelled → `cancelled` + return; `submitting` already → reconcile `adapter.find(message_id)`: found → record result, return. Mark `submitting`, `tries += 1`, commit. Send (no transaction). Tx2: `submitted` (+ `delivered` if `find` confirms), provider_ref, `sent_at`, conversation `last_message_at`, CRM activity `message.sent` ("Email sent (LOCAL — Mailpit): {subject}" / "WhatsApp (SIMULATED): …"). `AdapterError` → attempt back to `queued`, error_code, re-raise (task retries). `fail_message(engine, attempt_id, code)` on give-up.
- Routes (`/api/v1`): `POST /conversations` {lead_id, channel} (`conversation.send`), `GET /conversations` (`conversation.read`; filters), `GET /conversations/{id}`, `PATCH /conversations/{id}` {handling?, status?}, `GET /conversations/{id}/messages`, `POST /conversations/{id}/preview`, `POST /conversations/{id}/messages` {subject?, body} → 201 message (kicks worker).

- [ ] **Step 1: failing tests** — unit policy: `test_human_send_allowed`, `test_suppressed_denied`, `test_missing_address_denied`, `test_agent_send_denied_by_kill_switch`, `test_human_send_not_blocked_by_agent_kill_switch`. Template: `test_footer_and_greeting`. API: `test_send_email_queues_message_and_task`, `test_send_to_suppressed_contact_is_422_SEND_BLOCKED`, `test_lead_without_email_cannot_open_email_send`, `test_viewer_role_cannot_send` (analyst → 403), `test_preview_shows_mode_and_footer`, `test_simulated_channel_message_labelled_simulated`. Dispatcher (fake adapter): `test_dispatch_marks_delivered_and_writes_timeline`, `test_dispatch_rechecks_suppression_before_send` (suppress after queue, adapter.send never called, status cancelled), `test_crash_after_submit_reconciles_without_resend` (attempt left `submitting`, fake `find` True → no second send), `test_adapter_error_retries_then_fails` (3 failures → message failed). Mailpit integration: `test_human_email_appears_in_mailpit` (request_send → `run_pending` → Mailpit search finds subject, Message-ID).
- [ ] **Steps 2–5:** FAIL → implement → PASS → commit `P7: email composer, governed send and dispatcher`.

### Task 5: Agent email through the real pipeline

**Files:**
- Modify: `app/modules/orchestration/executors.py` (email.send → `request_send(..., sender_type="agent", run_id=run.id)`; output `{message_id, conversation_id, provider_mode: "LOCAL", status: "queued"}`; `provider_mode("email.send") == "LOCAL"`), `app/modules/tools/manifest.py` (email.send `provider_modes=("LOCAL",)`), `app/modules/governance/policy.py` (`PolicyInputs.suppressed`, DENY `SUPPRESSED` for side-effect tools, version `gov-2026.12-p7`), `app/modules/governance/service.py` (`evaluate_action(..., recipient=None)` → suppression lookup), `runner.py` (pass `data.get("to")`)
- Test: `tests/unit/test_policy.py` (extend), `tests/integration/test_agent_email.py`

- [ ] **Step 1: failing tests** — `test_policy_denies_suppressed_recipient`; `test_autonomous_agent_email_queues_local_message` (run completes; message queued, sender_type agent, run_id set); `test_approved_email_blocked_by_later_opt_out` (approval approved, then contact opts out → pending approval was cancelled → step skipped, no message); `test_agent_email_to_suppressed_address_denied` (policy step DENY SUPPRESSED, run failed POLICY_DENIED).
- [ ] **Steps 2–5:** FAIL → implement → PASS (update P6 tests expecting SIMULATED email) → commit `P7: agent email goes through the governed send pipeline`.

### Task 6: Inbound reply adapter (P7-05)

**Files:**
- Create: `app/modules/conversations/inbound.py`, `classify.py`
- Modify: `routes.py` (webhook + simulate-reply), `schemas.py`
- Test: `tests/unit/test_reply_classifier.py`, `tests/unit/test_webhook_signature.py`, `tests/integration/test_inbound_replies.py`

**Interfaces — Produces:**
- `classify.classify(text) -> Intent` with `intent ∈ opt_out, complaint, question, positive, negative, other`, rule-based; `opt_out` matches `stop`, `unsubscribe`, `opt out`, `remove me`, `do not contact` (word-boundary, case-insensitive). `complaint` → "spam", "complaint", "lawyer", "report you".
- `inbound.sign(secret, timestamp, body: bytes) -> str` (hex HMAC-SHA256 of `f"{ts}.".encode()+body`); `verify(secret, timestamp, signature, body, now) -> None` raises `AppError("WEBHOOK_UNAUTHENTICATED", 401)` on bad signature or |now−ts| > 300 s.
- `InboundEmail(event_id, from_address, to_address, subject, text, in_reply_to?)`.
- `ingest_email(db, event, now) -> IngestResult(status, conversation_id?, intent?)`: dedupe on `(provider="local-email", event_id)` (duplicate → `duplicate`); resolve: reply token from `to_address` (`reply+{token}@{reply_domain}`) → conversation; `in_reply_to` → outbound message `provider_ref` → conversation; both present and disagree, or none → `unmatched` (webhook_event only). Sender must equal the conversation contact's email, else `unmatched`. Then: opt_out → `suppress_contact(... source="reply")`, store inbound message, status `closed`; complaint → message + `needs_human` + `suppress_contact(reason="complaint")`; otherwise message `received`, status `replied` (`needs_human` for question), `cancel_outbound(conv, "REPLIED", only_agent=True)`. CRM activity `message.received` (actor_type `contact`) on the lead with intent.
- `POST /api/v1/webhooks/{provider}` (no auth; provider must be `local-email` else 404; headers `X-AISW-Timestamp`, `X-AISW-Signature`) → 200 `{status, …}`.
- `POST /api/v1/conversations/{id}/simulate-reply` {text} (`conversation.send`, local/test env only, email conversations with a sent message) → builds signed event and goes through `verify` + `ingest_email`.

- [ ] **Step 1: failing tests** — classifier table test; signature: `test_bad_signature_rejected`, `test_stale_timestamp_rejected`; integration: `test_reply_updates_conversation_and_timeline`, `test_duplicate_event_processed_once`, `test_unknown_token_is_unmatched_and_writes_nothing`, `test_cross_tenant_mismatch_is_unmatched`, `test_sender_mismatch_is_unmatched`, `test_stop_reply_suppresses_and_cancels_queued`, `test_reply_cancels_queued_agent_followup_but_keeps_human_message`, `test_webhook_route_rejects_unsigned` (401), `test_simulate_reply_route`.
- [ ] **Steps 2–5:** FAIL → implement → PASS → commit `P7: verified inbound reply ingestion`.

### Task 7: Website chat backend (P7-06)

**Files:**
- Create: `app/modules/conversations/chat.py`, `chat_routes.py`
- Modify: `app/api.py`, `app/modules/orchestration/worker.py` (`purge_chat` each pass)
- Test: `tests/integration/test_webchat.py`

**Interfaces — Produces:**
- Constants: `MAX_TEXT = 1000`, `MAX_VISITOR_MESSAGES = 30`, `PER_MINUTE = 6`, `SESSIONS_PER_HOUR = 200`; `AI_DISCLOSURE = "You are chatting with an AI assistant, not a person."`; `PRIVACY_NOTICE` (what is stored, 30-day retention, ask for a person any time).
- Staff: `GET/PUT /api/v1/businesses/{id}/chat-widget` {enabled} (`business.read` / `chat.configure`) → `{widget_key, enabled, retention_days, public_path: "/chat/{key}"}`.
- Public (no auth): `GET /api/v1/public/chat/{key}` → {business_name, disclosure, privacy_notice, retention_days}; `POST …/sessions` → {session_token, conversation_id} (token hashed in `visitor_token_hash`); `GET …/messages` and `POST …/messages` {text} with header `X-Chat-Session`; `POST …/handoff` {name?, email?}. Disabled/unknown key → 404; bad session → 401; limits → 422 `VALIDATION_ERROR` / 429 `RATE_LIMITED`.
- Answering (handling = agent): `retrieval.search` scoped to the widget's business; ANSWERED → `"{first sentence}" (source: {title})`; else abstain: "I don't have approved information on that. Would you like a person to follow up?" Message sender_type `agent`, mode LOCAL. Handling = human → no AI answer; staff reply via `request_send` (webchat, delivered in-transaction).
- `purge_chat(engine, now) -> int` deletes webchat conversations (and their messages) idle longer than the widget's `retention_days`.

- [ ] **Step 1: failing tests** — `test_disabled_widget_404`, `test_visitor_question_answered_from_approved_knowledge_with_source`, `test_unknown_question_abstains_and_offers_handoff`, `test_handoff_stops_ai_and_flags_needs_human`, `test_staff_reply_delivered_to_visitor`, `test_session_token_required`, `test_text_too_long_422`, `test_rate_limit_429`, `test_purge_removes_expired_chats_only`, `test_widget_key_resolves_tenant_only` (other tenant's conversation id unreachable).
- [ ] **Steps 2–5:** FAIL → implement → PASS → commit `P7: website chat backend`.

### Task 8: Web — inbox, thread, composer, lead and suppression UI (UX-016/017)

**Files:**
- Create: `apps/web/src/features/conversations/{types.ts,format.ts,format.test.ts,ConversationsInbox.tsx,ConversationThread.tsx,Composer.tsx,ModeBadge.tsx,LeadConversations.tsx}`, pages `(workspace)/conversations/page.tsx`, `(workspace)/conversations/[id]/page.tsx`
- Modify: `WorkspaceShell.tsx` (nav "Conversations"), `LeadDetail.tsx` (conversations panel, "Opted out" badge, "Record opt-out"), `crm` lead out (`suppressed: bool`), approval card shows provider mode
- Test: `format.test.ts`

**Interfaces — Produces:** `modeLabel(mode)` ("LOCAL — Mailpit test inbox" / "SIMULATED — not sent"); `statusText(status)` (queued → "Queued", submitted → "Sent to mail server", delivered → "Delivered to local inbox", simulated → "Recorded (simulated)", cancelled → "Cancelled", received → "Received"); composer shows mode, recipient, preview, policy result; blocked sends show reason text (`SUPPRESSED` → "This person opted out. Nothing will be sent.").

- [ ] **Step 1: failing tests** — `format.test.ts`: each mode/status/reason text; unknown values fall back to the raw code.
- [ ] **Steps 2–5:** FAIL → implement UI → `npm test`, `npm run typecheck` PASS → commit `P7: conversations inbox, composer and opt-out UI`.

### Task 9: Web — public chat widget and widget settings

**Files:**
- Create: `apps/web/src/app/chat/[key]/page.tsx`, `apps/web/src/features/webchat/{ChatWidget.tsx,WidgetSettings.tsx,api.ts}`
- Modify: business page (WidgetSettings)

- [ ] **Step 1:** widget shows disclosure + privacy notice before the first message; message list with AI/person labels; "Talk to a person" handoff form; handles 429/422 messages. Settings: enable toggle, link to open widget.
- [ ] **Step 2:** typecheck/lint pass; commit `P7: public chat widget and settings`.

### Task 10: E2E, seed, docs

**Files:**
- Create: `apps/web/e2e/communications.spec.ts`
- Modify: `app/seeds/demo.py` (enable a chat widget per business; print `widgets=`), `README.md` (P7 row, Mailpit usage), `Makefile` (`setup` accepts a mailpit already on PATH)
- Test: `tests/integration/test_seed_runs.py` (widgets idempotent)

- [ ] **Step 1: e2e specs** — (a) open lead → Email → compose → send → status reaches "Delivered to local inbox" → Mailpit API (`http://localhost:8025/api/v1/search`) finds the subject → "Simulate reply" text "Sounds good, tell me more" → thread shows reply, lead timeline shows "Reply received" → simulate "STOP" → lead shows "Opted out" and composer send is blocked. (b) enable chat widget → open `/chat/{key}` → disclosure visible → ask → answer or abstain shown → "Talk to a person" → staff inbox shows "Needs a person".
- [ ] **Step 2:** `make e2e` PASS; full `make lint`, pytest, vitest PASS; commit `P7: communications e2e, seed and docs`.
