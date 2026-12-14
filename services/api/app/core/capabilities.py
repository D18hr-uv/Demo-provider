"""P11-07 capability truth matrix (spec "Feature readiness labels", F-001..F-028).

The single source for what this prototype really does. The status page, the API and
docs/investor/capability-matrix.md are all generated from this tuple; a unit test checks every
label, every evidence path and that the committed doc is current. Never label anything beyond what
the code does: a UI is not a capability.
"""

from dataclasses import dataclass

LABELS = ("LOCAL_REAL", "SANDBOX_REAL", "LIVE_PRODUCTION", "SIMULATED", "PLANNED", "DISABLED")

T = "services/api/tests/integration/"
E2E = "apps/web/e2e/"


@dataclass(frozen=True)
class Capability:
    id: str
    name: str
    status: str
    evidence: tuple[str, ...]
    limitation: str
    production_target: str


CAPABILITIES: tuple[Capability, ...] = (
    Capability("F-001", "Multi-tenant workspaces", "LOCAL_REAL",
               (T + "test_tenants.py", T + "test_route_sweep.py"),
               "Tenant checks are in application code; no database row-level security yet.",
               "Row-level security, regional cells"),
    Capability("F-002", "Business configuration", "LOCAL_REAL",
               (T + "test_businesses.py", T + "test_catalog.py"),
               "Two synthetic businesses are seeded; no customer has configured one.",
               "Fully working"),
    Capability("F-003", "Agent builder", "LOCAL_REAL",
               (T + "test_agents.py", T + "test_grants.py"),
               "Fixed roles and tools; no custom tool authoring.", "Permission-bound tools"),
    Capability("F-004", "Knowledge engine", "LOCAL_REAL",
               (T + "test_knowledge_search.py", T + "test_knowledge_lifecycle.py"),
               "Local keyword/embedding search on uploaded files; answers are extractive, "
               "no hosted language model.", "Source rights and freshness at scale"),
    Capability("F-005", "Lead import", "LOCAL_REAL", (T + "test_lead_imports.py",),
               "CSV only; no CRM or data-provider connectors.", "All six connector classes"),
    Capability("F-006", "Sales intelligence", "LOCAL_REAL",
               (T + "test_qualification.py", T + "test_research.py"),
               "Research uses synthetic local web pages, labelled simulated in the evidence; "
               "scoring rules are configurable.", "Signals and enrichment at scale"),
    Capability("F-007", "CRM", "LOCAL_REAL", (T + "test_crm_leads.py",),
               "Built-in CRM only; no external CRM sync.", "Customisation, audit, external sync"),
    Capability("F-008", "Email", "LOCAL_REAL", (T + "test_mailpit_send.py",),
               "Local test email: delivered to Mailpit on this computer, never to real inboxes.",
               "Deliverability and consent controls"),
    Capability("F-009", "Website chat", "LOCAL_REAL", (T + "test_webchat.py",),
               "Runs on the local site; not installed on any customer website.",
               "Customer site install and scaling"),
    Capability("F-010", "Contact forms", "PLANNED", (),
               "Not built in Stage A.", "Approved form connectors with anti-abuse"),
    Capability("F-011", "WhatsApp", "SIMULATED", (T + "test_dispatcher.py",),
               "Simulated WhatsApp: messages are recorded locally, nothing is sent.",
               "Official platform integration"),
    Capability("F-012", "SMS", "SIMULATED", (T + "test_dispatcher.py",),
               "Simulated SMS: messages are recorded locally, nothing is sent.",
               "Registered, compliant provider paths"),
    Capability("F-013", "LinkedIn", "SIMULATED", (T + "test_dispatcher.py",),
               "Simulated LinkedIn: no account is contacted; no scraping.",
               "Approved partner integration only"),
    Capability("F-014", "Voice", "SIMULATED", (T + "test_dispatcher.py",),
               "No calls are made; the AI demo host speaks in text only.",
               "Production telephony and realtime voice"),
    Capability("F-015", "Scheduling", "LOCAL_REAL",
               (T + "test_availability_api.py", T + "test_public_booking.py"),
               "Local calendar only; no Google or Microsoft calendar sync.",
               "Calendar adapters with double-booking controls"),
    Capability("F-016", "Own meeting room", "LOCAL_REAL",
               (T + "test_room_tokens.py", E2E + "meeting.spec.ts"),
               "Local LiveKit server; guests outside this network need the documented tunnel "
               "setup. No load or region testing.", "Production realtime deployment"),
    Capability("F-017", "External meeting integration", "PLANNED", (),
               "No Zoom, Meet or Teams integration.", "Sandbox-tested adapters"),
    Capability("F-018", "Demo Studio", "LOCAL_REAL",
               (T + "test_demos_api.py", T + "test_demo_publish.py", E2E + "demo-studio.spec.ts"),
               "Text and slide steps plus browser actions; no video or voice narration.",
               "Production scheduling and media"),
    Capability("F-019", "Browser demo", "LOCAL_REAL",
               (T + "test_browser_egress.py", T + "test_host_real_browser.py",
                E2E + "browser-demo.spec.ts"),
               "Local isolated Chromium; guests see a screenshot after each action, not live "
               "video. Process isolation, not container isolation.", "Remote sandbox pools"),
    Capability("F-020", "Media/presentation demos", "LOCAL_REAL", (T + "test_demos_api.py",),
               "Uploaded images on local storage.", "Scaled storage and streaming"),
    Capability("F-021", "Avatar", "PLANNED", (),
               "No avatar; the AI host is shown as a labelled tile.", "Live vendor integration"),
    Capability("F-022", "Usage ledger", "LOCAL_REAL",
               (T + "test_usage_ledger.py", T + "test_usage_summary.py"),
               "Prototype rate card estimates; not reconciled with any provider invoice.",
               "Reconciliation, invoicing and payment"),
    Capability("F-023", "Subscription", "PLANNED", (),
               "No plans, payments or taxes.", "Payment provider and taxes"),
    Capability("F-024", "Analytics", "LOCAL_REAL", (T + "test_analytics.py",),
               "Computed on request from local records; current-stage snapshot for the funnel.",
               "Warehouse and enterprise analytics"),
    Capability("F-025", "Governance", "LOCAL_REAL",
               (T + "test_governance.py", T + "test_approvals.py"),
               "Policy engine and approvals work; policy administration screens are minimal.",
               "Full policy administration"),
    Capability("F-026", "Privacy workflows", "PLANNED", (),
               "Suppression (do-not-contact) works; export, retention and deletion workflows are "
               "not built.", "Jurisdiction-complete workflows validated by counsel"),
    Capability("F-027", "Global cloud", "PLANNED", (),
               "Runs on one computer.", "Regional cells and disaster recovery"),
    Capability("F-028", "Enterprise security assurance", "LOCAL_REAL",
               (T + "test_route_sweep.py", T + "test_privacy_regression.py",
                T + "test_browser_egress.py"),
               "Controls and test evidence only. No audit or certification.",
               "Independent audits if pursued"),
)  # fmt: skip


def render_markdown() -> str:
    lines = [
        "# Capability truth matrix",
        "",
        "Generated from `services/api/app/core/capabilities.py` by `make capability-matrix`. "
        "Do not edit by hand.",
        "",
        "Labels: **LOCAL_REAL** real function on local infrastructure and data; **SANDBOX_REAL** "
        "real provider sandbox; **LIVE_PRODUCTION** production provider (none here); "
        "**SIMULATED** controlled local substitute that never contacts or charges a real "
        "provider; **PLANNED** not implemented; **DISABLED** built but switched off.",
        "",
        "| ID | Capability | Status | Limitation in this prototype | Funded target | Evidence |",
        "|---|---|---|---|---|---|",
    ]
    for c in CAPABILITIES:
        ev = "<br>".join(f"`{p}`" for p in c.evidence) or "—"
        lines.append(
            f"| {c.id} | {c.name} | {c.status} | {c.limitation} | {c.production_target} | {ev} |"
        )
    counts = {label: sum(1 for c in CAPABILITIES if c.status == label) for label in LABELS}
    lines += ["", "Totals: " + ", ".join(f"{k} {v}" for k, v in counts.items() if v), ""]
    return "\n".join(lines)
