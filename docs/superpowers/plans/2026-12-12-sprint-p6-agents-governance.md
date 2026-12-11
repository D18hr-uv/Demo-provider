# Sprint P6 — Agents, governance and workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Agents run bounded, deterministic tasks against a lead through a durable Postgres task queue; every tool call passes the policy evaluator; side effects that need approval wait for a human approval bound to the exact payload; runs can be paused, resumed, cancelled and stopped tenant-wide; a worker restart loses nothing and an approved action runs exactly once.

**Architecture:** New module `app/modules/orchestration/` (tasks/outbox, runs, tool registry executors, deterministic planner, runner, approvals, controls, worker). The existing P2 `governance.policy.evaluate` gains a kill-switch input and records the run it served. The API writes the run row and its task in one transaction (transactional outbox, ADR-007) and kicks the worker after the response; `make worker` is the durable loop that also recovers expired leases. Web adds a run panel on the agent page, a run timeline page, an approvals inbox and an emergency-stop control.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Postgres 18 (`FOR UPDATE SKIP LOCKED`), pytest; Next.js 16, vitest, Playwright.

**Spec:** `docs/reference/compendium.txt` — P6 roadmap (lines 5043-5058), sprint list (5248-5258), policy algorithm (2306-2321), tool contract (2322-2342), worker contract (2343-2353), data model `agent_runs` / `tasks` / `approval_requests` / `outbox_events` (2660-2816), approval UX (3606-3615), FR-GOV-001..008 (1425-1432), kill switch (497).

## Global Constraints

- "Every side-effecting agent tool call passes a deterministic policy decision." (FR-GOV-001) — no tool executes without a recorded `policy_decisions` row for that call.
- "Approval is bound to an exact action payload/version; material change invalidates it." (FR-GOV-008)
- "Support approval workflow with approver, expiry, reason, revalidation and audit." (FR-GOV-004)
- "A kill switch must disable autonomous external actions without disabling read-only access." (line 497)
- "Provide tenant-level and platform emergency stop." (FR-GOV-006) — tenant-level only in Stage A; platform stop is out of scope (no platform operator role exists yet).
- Worker: "Claim work atomically with lease/expiry", "bounded retries and jitter", "Before side effect, re-check cancellation, suppression, approval expiry and current policy", "Use an idempotency key for provider operation." (2343-2353)
- "Model output never directly triggers arbitrary code." — Stage A has no model: the planner is a pure function of (agent role, lead, business); tools come only from the code manifest.
- Agent runs record agent version, prompt version and model version (FR-AGENT-004); `model_version = "deterministic-runner/1"`.
- External tools stay SIMULATED in P6 (`email.send`, `meeting.book` write a simulated outbox row, labelled SIMULATED). Real local email is P7.
- Envelope `{"data","meta"}`, `AppError(code,msg,status)`, tenant-scoped everything, composite tenant FKs; no secrets in commits; Homebrew services, no Docker.

## Review Focus

1. Double approval click / two workers / retry after crash → the side effect row exists once (`tool_executions` unique idempotency key); test in Task 7.
2. Approval edited after the approver opened it → approving with the old hash is refused 409 `APPROVAL_PAYLOAD_CHANGED`; test in Task 5.
3. Emergency stop while a run is waiting for approval → approving still records the decision but nothing executes until the stop is lifted and the run is resumed; test in Task 6.
4. A grant revoked or agent paused between approval and execution → re-evaluated policy denies; the action does not run; test in Task 5.
5. A run whose plan is longer than the step budget, or a tool input that fails its schema → run fails with a reason, never loops; tests in Task 3.

---

### Task 1: Durable task queue (P6-01)

**Files:**
- Create: `services/api/app/modules/orchestration/__init__.py`, `orchestration/tasks.py`, `orchestration/models.py` (Task only in this task)
- Create: migration `0014_p6_tasks.py`
- Modify: `app/db/models.py`, `tests/conftest.py` (APP_TABLES)
- Test: `tests/integration/test_tasks.py`

**Interfaces — Produces:**
- `Task` table `tasks`: id, tenant_id, kind, ref_id, status (`queued|running|done|failed|cancelled`), attempts, max_attempts (3), run_after, lease_expires_at, last_error, created_at, updated_at, finished_at. Partial unique index `(tenant_id, kind, ref_id) WHERE status='queued'`.
- `enqueue(db, tenant_id, kind: str, ref_id: UUID, run_after: datetime | None = None) -> Task` — returns the existing queued task for (kind, ref_id) if one exists.
- `claim(engine, now: datetime, limit=10) -> list[ClaimedTask]` — one transaction, `FOR UPDATE SKIP LOCKED`, picks queued with `run_after <= now` and running with `lease_expires_at < now`; sets running, attempts+1, lease = now + `LEASE = 5 min`. A reclaimed task whose attempts already reached max becomes `failed` with `last_error="TOO_MANY_ATTEMPTS"` and is returned in a separate `gave_up` list via `ClaimResult(claimed, gave_up)`.
- `complete(engine, task_id)`, `fail_or_retry(engine, task_id, error: str, now) -> Literal["retry","failed"]` — retry sets queued with `run_after = now + backoff(attempts)`, `backoff(n) = 2**n seconds + uniform(0, 1)`.
- `cancel_for(db, tenant_id, kind, ref_id)` — queued tasks for the ref become cancelled.

- [ ] Step 1: tests: `test_enqueue_dedupes_queued`, `test_claim_takes_each_task_once` (two claims, second gets nothing), `test_expired_lease_is_reclaimed`, `test_retry_backs_off_then_fails_after_max_attempts`, `test_reclaim_after_max_attempts_gives_up`, `test_cancel_for_only_touches_queued`. Run → FAIL (module missing).
- [ ] Step 2: model + migration (autogenerate `--rev-id 0014`) + functions. Run → PASS. `alembic check` clean.
- [ ] Step 3: commit `P6: durable task queue with leases, retries and dedupe`.

### Task 2: Agent runs and step events (P6-02)

**Files:**
- Modify: `orchestration/models.py` (AgentRun, AgentRunStep), migration `0015_p6_runs.py`
- Create: `orchestration/schemas.py`, `orchestration/service.py`, `orchestration/routes.py`; register router in `app/api.py`
- Modify: `core/permissions.py`: `agent.run` = owner, admin, sales_manager, sales_member; `agent.control` = owner, admin, sales_manager; `approval.decide` = owner, admin, sales_manager, approver; `governance.emergency_stop` = owner, admin.
- Test: `tests/integration/test_agent_runs.py`

**Interfaces — Produces:**
- `AgentRun` (`agent_runs`): id, tenant_id, agent_id, agent_version, prompt_version, model_version, lead_id (nullable, composite FK to leads), goal (text), status (`queued|running|waiting_approval|paused|completed|failed|cancelled`), plan_json (list of planned calls, set on first advance), cursor (int), step_budget (8), steps_used, error_code, pause_reason, created_by, created_at, started_at, ended_at.
- `AgentRunStep` (`agent_run_steps`, append-only via UPDATE trigger like lead_scores): id, tenant_id, run_id, seq (unique per run), kind (`started|plan|policy|approval_requested|approval_decided|tool_result|blocked|skipped|paused|resumed|cancelled|completed|failed`), tool_name, summary, data_json, decision_id, created_at.
- `start_run(db, ctx, agent_id, lead_id) -> AgentRun` — agent must be `active` (409 `AGENT_NOT_ACTIVE`), lead in tenant (404), emergency stop off (409 `EMERGENCY_STOP_ACTIVE`, Task 6 adds the check); writes run + `enqueue(…, "agent_run.advance", run.id)` in the same transaction.
- `add_step(db, run, kind, summary, tool_name=None, data=None, decision_id=None) -> AgentRunStep` (seq = max+1 under the run row lock).
- Routes: `POST /agents/{id}/runs {lead_id}` → 202 RunOut; `GET /agents/{id}/runs`; `GET /agent-runs/{id}` → RunOut with `steps`, `pending_approval`; `GET /agent-runs?lead_id=`.
- Route kick: after commit, `request.app.state.run_worker` (partial of `worker.run_pending`, Task 7; until then a no-op hook) in BackgroundTasks.

- [ ] Step 1: tests: `test_start_run_queues_task_in_same_transaction`, `test_start_run_requires_active_agent`, `test_run_is_tenant_scoped`, `test_viewer_roles_cannot_start_runs` (analyst 403), `test_steps_are_append_only` (UPDATE raises). Run → FAIL.
- [ ] Step 2: implement. Run → PASS. Commit `P6: agent runs and step events`.

### Task 3: Tool registry executors, planner and runner — read-only path (P6-03)

**Files:**
- Modify: `app/modules/tools/manifest.py` — `ToolSpec` gains `input_model: type[BaseModel]`, `timeout_s: int`, `idempotent: bool`; models `KnowledgeSearchIn{query:str(1..300)}`, `LeadReadIn{lead_id}`, `NoteIn{lead_id, body:str(1..2000)}`, `EmailIn{lead_id, to:EmailStr, subject:str(1..200), body:str(1..5000)}`, `MeetingIn{lead_id, starts_at, duration_min:15..120}`.
- Create: `orchestration/executors.py`, `orchestration/planner.py`, `orchestration/runner.py`; model `ToolExecution` (`tool_executions`: tenant_id, run_id, seq, tool_name, idempotency_key unique per tenant, input_json, output_json, status `started|succeeded|failed`, provider_mode, created_at, finished_at) and `SimulatedMessage` (`simulated_outbox`: tenant_id, execution_id unique, channel, to, subject, body, lead_id, created_at). Migration `0016_p6_tools.py`.
- Modify: `governance/models.py` + `governance/service.py`: `PolicyDecision.run_id` nullable; `evaluate_action(..., run_id=None, actor_user_id=None)`.
- Test: `tests/unit/test_planner.py`, `tests/integration/test_runner.py`

**Interfaces:**
- `planner.plan(role: str, lead: LeadView, business_name: str) -> list[PlannedCall]` (pure; `PlannedCall(tool_name, input: dict, purpose: str)`):
  - research / qualification / generalist: `lead.read`, `knowledge.search` (query = lead's notes or "<company> <industry>" fallback).
  - outreach / sales: `lead.read`, `knowledge.search`, `email.send` (to = lead email; subject "<business> for <company>"; body built from template + first evidence sentence; if lead has no email the call is omitted and plan records why).
  - follow_up: `lead.read`, `crm.note.create` (body "Follow-up planned by <agent>").
  - demo: `lead.read`, `knowledge.search`, `meeting.book` (next weekday 10:00 UTC from `run.created_at`, 30 min).
- `executors.execute(db, tenant_id, run, call, execution: ToolExecution) -> dict` — `lead.read` returns name/company/stage/qualification (no notes body beyond 300 chars); `knowledge.search` uses `knowledge.service` agent-scoped search and returns status + up to 3 evidence titles/snippets; `crm.note.create` records lead activity `agent.note`; `email.send`/`meeting.book` insert `SimulatedMessage` (provider_mode SIMULATED).
- `runner.advance(engine, run_id, now) -> str` (returns final status for this pass). Per step, in order: lock run; stop unless status in (queued, running); on first pass set running + record `started` and `plan` steps; if cursor == len(plan) → `completed`; if steps_used ≥ step_budget → failed `STEP_BUDGET_EXCEEDED`; validate input via `input_model` (failed `INVALID_TOOL_INPUT`); evaluate policy (records decision with run_id; `policy` step); DENY → `blocked` step, run failed `POLICY_DENIED`; REQUIRE_APPROVAL → Task 5; ALLOW → get-or-create `ToolExecution(idempotency_key=f"{run.id}:{cursor}")`, execute + mark succeeded + `tool_result` step + cursor/steps_used += 1 in one transaction (all Stage A executors are in-database; see ruling).

- [ ] Step 1: unit tests for planner: research plan has 2 read-only calls; outreach plan ends in `email.send` with lead email; outreach without lead email omits it; same inputs → identical plan. Run → FAIL.
- [ ] Step 2: integration tests: `test_research_agent_completes_read_only_run` (acceptance "Agent executes read-only task": status completed, steps started/plan/policy/tool_result×2/completed, 2 ALLOW decisions with run_id); `test_ungranted_tool_is_blocked` (follow_up agent without crm.note.create grant → failed POLICY_DENIED, no activity written); `test_step_budget_stops_run`; `test_invalid_tool_input_fails_run` (monkeypatch planner). Run → FAIL.
- [ ] Step 3: implement. Run → PASS. Commit `P6: tool registry executors, deterministic planner and runner`.

### Task 4: Policy evaluator additions (P6-04)

**Files:** Modify `governance/policy.py`, `governance/service.py`; Test `tests/unit/test_policy.py` (extend), `tests/integration/test_governance.py` (extend).

**Interfaces:** `PolicyInputs.emergency_stop: bool = False` (included in `inputs_hash`); `POLICY_VERSION = "gov-2026.12-p6"`. Order: missing input → DENY `MISSING_POLICY_INPUT`; emergency stop AND tool side-effecting → DENY `KILL_SWITCH`; then existing checks. Read-only tools under emergency stop still ALLOW. `evaluate_action` reads the tenant's stop state (Task 6 table; until then `False` via `controls.is_stopped`, created here as a stub returning False — Task 6 fills it).

- [ ] Step 1: tests `test_kill_switch_denies_side_effects_only`, `test_kill_switch_changes_inputs_hash`, existing policy tests updated for the new version string. Run → FAIL.
- [ ] Step 2: implement; Run → PASS. Commit `P6: kill switch in the policy evaluator`.

### Task 5: Approval requests bound to the payload (P6-05)

**Files:** Create `orchestration/approvals.py`; model `ApprovalRequest` (`approval_requests`: tenant_id, run_id, seq (plan cursor), decision_id, tool_name, payload_json, payload_hash, status `pending|approved|rejected|expired|superseded|cancelled`, expires_at, requested_at, decided_by, decided_at, reason, supersedes_id); migration `0017_p6_approvals.py`; routes `GET /approvals?status=pending`, `GET /approvals/{id}`, `POST /approvals/{id}/approve {payload_hash, reason?}`, `POST /approvals/{id}/reject {reason}`, `POST /approvals/{id}/revise {input}`. Test `tests/integration/test_approvals.py`.

**Interfaces:**
- `payload_hash(payload) -> str` = sha256 of canonical JSON of `{tool_name, tool_version, agent_id, agent_version, run_id, seq, input}`.
- `APPROVAL_TTL = timedelta(hours=24)`.
- Runner REQUIRE_APPROVAL: no approval for (run, cursor) → create pending approval + `approval_requested` step, run `waiting_approval`. Approved & unexpired & `sha256(payload_json) == payload_hash` → execute with `payload_json["input"]` (re-evaluated policy must not be DENY). Rejected / expired / cancelled → `skipped` step, cursor += 1. Pending → stays waiting.
- approve: permission `approval.decide`; 409 `APPROVAL_NOT_PENDING`; past expiry → status expired + 409 `APPROVAL_EXPIRED` (and the run is re-queued so it records the skip); body hash ≠ stored hash → 409 `APPROVAL_PAYLOAD_CHANGED`; run not in waiting_approval/paused → 409 `RUN_NOT_ACTIVE`; on success re-queue the run (unless paused) and record `approval_decided` step + lead activity `agent.approval_decided`.
- reject: reason ≥ 5 chars (`REASON_REQUIRED`); re-queue run.
- revise: re-validate input with the tool's `input_model` (422 with fields), old → superseded, new pending approval with new hash and fresh expiry; returns the new approval.
- ApprovalOut shows: tool, risk class, provider mode, recipient/subject/body (the input), policy outcome + reason codes, payload_hash, expires_at, run/agent/lead names.

- [ ] Step 1: tests: `test_outreach_run_waits_for_approval` (supervised outreach agent → waiting_approval, no simulated message); `test_approved_action_runs_once` (approve → completed, exactly 1 simulated message; approving again → 409 APPROVAL_NOT_PENDING; extra worker pass adds nothing); `test_changed_payload_is_rejected` (revise then approve with old hash → 409 APPROVAL_PAYLOAD_CHANGED; with new hash → sends revised subject); `test_expired_approval_is_rejected` (clock past expiry → 409 APPROVAL_EXPIRED, run completes with skipped step, no message); `test_rejected_approval_skips_the_action`; `test_policy_rechecked_after_approval` (revoke email.send grant after approval → run failed POLICY_DENIED, no message); `test_only_approvers_decide` (sales_member 403; approver role 200); `test_autonomous_agent_sends_without_approval`. Run → FAIL.
- [ ] Step 2: implement. Run → PASS. Commit `P6: approval requests bound to payload hash with expiry`.

### Task 6: Pause, resume, cancel and emergency stop (P6-06)

**Files:** Create `orchestration/controls.py`; model `EmergencyStop` (`emergency_stops`, append-only: tenant_id, active bool, reason, actor_id, created_at); migration `0018_p6_controls.py`; routes `POST /agent-runs/{id}/pause|resume|cancel`, `GET /governance/emergency-stop`, `POST /governance/emergency-stop {active, reason}`. Test `tests/integration/test_run_controls.py`.

**Interfaces:**
- `is_stopped(db, tenant_id) -> bool` (latest row's `active`).
- pause: from queued/running/waiting_approval → paused (`pause_reason="manual"`), cancel queued tasks, `paused` step. resume: paused → queued + enqueue (409 `EMERGENCY_STOP_ACTIVE` while stopped). cancel: any non-terminal → cancelled, pending approvals → cancelled, queued tasks cancelled, `cancelled` step. Terminal runs → 409 `RUN_FINISHED`.
- Emergency stop on (reason ≥ 5 chars): append row; every non-terminal run in the tenant → paused with `pause_reason="emergency_stop"`; queued tasks cancelled. Off: append row; runs stay paused (a human resumes). `start_run` refuses while on.
- Runner also re-checks `is_stopped` via policy (Task 4) at each side effect: DENY KILL_SWITCH there pauses the run (`pause_reason="emergency_stop"`) instead of failing it.

- [ ] Step 1: tests: `test_pause_then_resume_completes`; `test_cancel_cancels_pending_approval`; `test_emergency_stop_pauses_runs_and_blocks_new_ones`; `test_emergency_stop_keeps_read_only_access` (knowledge search tester still answers); `test_approval_during_emergency_stop_does_not_execute` (approve → recorded; no message; lift stop + resume → message once); `test_only_owner_admin_toggle_stop`. Run → FAIL.
- [ ] Step 2: implement. Run → PASS. Commit `P6: pause, resume, cancel and tenant emergency stop`.

### Task 7: Worker loop, crash recovery and idempotency (P6-08)

**Files:** Create `orchestration/worker.py` (`run_pending(engine, now=None, limit=10) -> int`, `expire_approvals(engine, now)`, `main()` loop: poll every 2 s, SIGINT exits); `app/main.py` sets `app.state.run_worker`; `Makefile` `worker` target runs both knowledge and agent workers (`make worker`), README. Test `tests/integration/test_worker_recovery.py`.

**Interfaces:** `run_pending`: `expire_approvals`, `claim`, for each claimed `runner.advance` then `complete`; exception → `fail_or_retry`; `gave_up` → run failed `WORKER_GAVE_UP` + `failed` step. `expire_approvals` marks pending approvals past expiry as expired and re-queues their runs.

- [ ] Step 1: tests: `test_restart_does_not_lose_accepted_task` (start run without kick; claim then abandon; advance clock past LEASE; `run_pending` → completed); `test_crash_after_side_effect_does_not_repeat_it` (monkeypatch to raise after execution commit but before task completes → retry pass completes, exactly 1 simulated message); `test_two_workers_do_not_double_execute` (two threads `run_pending` on the same approved run → 1 message); `test_failing_step_retries_then_fails_run` (executor raises every time → after 3 attempts run failed WORKER_GAVE_UP or TOO_MANY_ATTEMPTS, step recorded); `test_expiry_sweep_skips_action`. Run → FAIL.
- [ ] Step 2: implement. Run → PASS. Commit `P6: worker loop with lease recovery, retries and idempotent execution`.

### Task 8: Agent run UI, approvals inbox, emergency stop (P6-07)

**Files:** `apps/web/src/features/orchestration/` (`types.ts`, `format.ts` + `format.test.ts`, `RunPanel.tsx` on agent detail: lead picker + "Run agent" + recent runs; `RunTimeline.tsx`; `ApprovalCard.tsx`; `EmergencyStop.tsx` banner/control in workspace layout); pages `src/app/(workspace)/runs/[id]/page.tsx`, `src/app/(workspace)/approvals/page.tsx`; nav link "Approvals" with pending count; `e2e/agents-approvals.spec.ts`.

**Behaviour:** run page polls every 2 s while queued/running; shows status, agent/prompt/model version, step timeline (policy outcome + reason codes, tool result summary), controls (Pause/Resume/Cancel by permission). Approval card: "Send email to <to>", provider mode SIMULATED, policy decision + reason codes, message preview, payload hash (first 12 chars), expires in, buttons Approve / Reject (reason) / Edit and resubmit (subject/body form). Emergency stop: owner/admin see "Emergency stop" button (reason prompt); when active every workspace page shows a red banner "Emergency stop is on — agents cannot take actions." with "Turn off".
`format.ts`: `runStatusLabel`, `stepText(step)`, `expiresIn(iso, now)`, `shortHash`. Unit tested.

- [ ] Step 1: vitest for `format.ts` → FAIL; implement → PASS.
- [ ] Step 2: E2E: log in as seeded founder, open Owen — Outreach, run on a lead, see "Waiting for approval", open Approvals, edit subject, approve, see run Completed with "Email sent (SIMULATED)". Second spec: turn emergency stop on → banner visible → turn off.
- [ ] Step 3: commit `P6: agent run timeline, approvals inbox and emergency stop UI`.

### Task 9: Demo seed and docs

**Files:** `app/seeds/demo.py` (`seed_runs(engine)`: per tenant, if no runs exist: one completed research run for the first qualified lead, one outreach run left waiting for approval; set Owen's preset to `supervised`), `tests/integration/test_seed_runs.py`, README (P6 done, `make worker`).

- [ ] Step 1: test seed idempotent: twice → still 2 runs per Northstar tenant; one completed, one waiting_approval with a pending approval. FAIL → implement → PASS.
- [ ] Step 2: full checks: `make lint`, `make test`, `make e2e`, `make check-secrets`, `alembic check`, downgrade/upgrade round trip 0013↔head. Commit `P6: demo runs seed and docs`.
