"""P11-07 capability truth matrix: one label per spec capability, every claim backed by a file
in the repo, channel labels in step with the adapters, and the committed doc in step with code."""

import re
from pathlib import Path

from app.adapters.channels import CHANNEL_MODES
from app.core.capabilities import CAPABILITIES, LABELS, render_markdown

ROOT = Path(__file__).resolve().parents[4]
SPEC = ROOT / "docs/reference/compendium.txt"


def test_every_spec_capability_once_with_a_valid_label() -> None:
    spec_ids = sorted(set(re.findall(r"^\s*(F-0\d\d)\s", SPEC.read_text(), re.M)))
    ids = [c.id for c in CAPABILITIES]
    assert sorted(ids) == spec_ids and len(ids) == len(set(ids)) == 28
    assert LABELS == (
        "LOCAL_REAL",
        "SANDBOX_REAL",
        "LIVE_PRODUCTION",
        "SIMULATED",
        "PLANNED",
        "DISABLED",
    )
    for c in CAPABILITIES:
        assert c.status in LABELS, c.id
        assert c.limitation, c.id


def test_every_claim_points_at_evidence_that_exists() -> None:
    for c in CAPABILITIES:
        if c.status == "PLANNED":
            assert not c.evidence, f"{c.id} is planned but cites evidence"
            continue
        assert c.evidence, c.id
        for path in c.evidence:
            assert (ROOT / path).exists(), f"{c.id}: {path} missing"


def test_nothing_claims_production() -> None:
    assert not [c.id for c in CAPABILITIES if c.status == "LIVE_PRODUCTION"]


def test_channel_labels_match_the_adapters() -> None:
    by_name = {c.name: c for c in CAPABILITIES}
    for name, channel in (("WhatsApp", "whatsapp"), ("SMS", "sms"), ("LinkedIn", "linkedin"),
                          ("Voice", "voice")):  # fmt: skip
        assert by_name[name].status == CHANNEL_MODES[channel], name


def test_committed_matrix_doc_matches_the_code() -> None:
    doc = ROOT / "docs/investor/capability-matrix.md"
    assert doc.read_text() == render_markdown(), "run: make capability-matrix"
