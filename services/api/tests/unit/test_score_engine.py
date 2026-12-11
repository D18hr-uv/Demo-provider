"""FR-LEAD-008/009: deterministic weighted score engine (pure; no DB, no clock)."""

import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from app.modules.qualification.engine import ENGINE_VERSION, Fact, score
from app.modules.qualification.rules import IcpRules

AS_OF = date(2026, 12, 1)
RULES = IcpRules.model_validate(
    {
        "company_fit": {
            "industries": ["Logistics", "Manufacturing"],
            "countries": ["IN"],
            "employee_min": 50,
            "employee_max": 500,
        },
        "role": {"title_keywords": ["head of operations", "COO"]},
        "need": {"keywords": ["approval", "workflow"]},
        "timing": {"window_days": 180},
        "exclusions": [
            {"field": "employee_count", "op": "gt", "value": 5000, "reason": "Enterprise"},
            {"field": "country", "op": "in", "value": ["XX"], "reason": "Not served"},
        ],
        "qualify_threshold": 60,
    }
)
_n = 0


def fact(key, value, conf="0.80", status="unverified", observed=None, expires=None, item=None):  # type: ignore[no-untyped-def]
    global _n
    _n += 1
    return Fact(
        item_id=item or f"00000000-0000-0000-0000-{_n:012d}",
        key=key,
        value=value,
        confidence=Decimal(conf),
        status=status,
        observed_at=observed,
        expires_at=expires or datetime(2027, 6, 1, tzinfo=UTC),
        source_uri=f"https://src.example/{key}/{_n}",
        excerpt=f"{key}: {value}",
    )


def full_facts() -> list[Fact]:
    return [
        fact("industry", "Logistics"),
        fact("country", "IN"),
        fact("employee_count", 240),
        fact("job_title", "Head of Operations"),
        fact("stated_need", "Approvals run on spreadsheets"),
        fact("timing_signal", "Hiring ops lead", observed=date(2026, 11, 1)),
        fact("budget_signal", "confirmed"),
    ]


def crit(result, code):  # type: ignore[no-untyped-def]
    return next(c for c in result.criteria if c.code == code)


def test_full_match_scores_every_point() -> None:
    r = score(full_facts(), RULES, 3, AS_OF)
    assert r.score == 100 - 5 + 4  # data_confidence = 1.0 coverage x 0.80 confidence = 4 points
    assert r.result == "qualified"
    assert r.confidence == Decimal("0.80")
    assert r.rule_version == 3 and r.engine_version == ENGINE_VERSION
    assert crit(r, "company_fit").points == Decimal("30.00")
    assert crit(r, "role").status == "matched"
    assert "ROLE_MATCHED" in r.reason_codes and "QUALIFIED" in r.reason_codes
    assert r.missing == []
    ev = crit(r, "role").evidence[0]
    assert ev["source_uri"].startswith("https://src.example/job_title")
    assert ev["excerpt"] == "job_title: Head of Operations"


def test_missing_evidence_is_never_negative_proof() -> None:
    r = score([fact("job_title", "Head of Operations")], RULES, 1, AS_OF)
    assert r.result == "needs_research"
    assert r.result != "not_qualified"
    for code in ("company_fit", "need", "timing", "commercial"):
        c = crit(r, code)
        assert c.status == "missing", code
        assert c.points == 0
        assert "not counted against" in c.explanation
    assert "NEED_MISSING" in r.reason_codes
    assert {m.get("criterion") for m in r.missing} >= {
        "company_fit",
        "need",
        "timing",
        "commercial",
    }
    # 80 criterion points + 5 x (1 - 15/95) data-confidence points still at stake
    assert r.missing_potential == Decimal("84.21")


def test_negative_evidence_can_disqualify() -> None:
    facts = [
        fact("industry", "Construction"),
        fact("country", "IN"),
        fact("employee_count", 3000),
        fact("job_title", "Site Engineer"),
        fact("stated_need", "Concrete pricing"),
        fact("timing_signal", "Old news", observed=date(2024, 1, 1)),
        fact("budget_signal", "none"),
    ]
    r = score(facts, RULES, 1, AS_OF)
    assert r.result == "not_qualified"
    assert crit(r, "timing").status == "unmatched"
    assert "TIMING_STALE" in r.reason_codes
    assert crit(r, "company_fit").status == "partial"  # country matches, others do not
    assert crit(r, "company_fit").points == Decimal("10.00")


def test_exclusion_fires_only_on_evidence() -> None:
    big = [*full_facts()[:2], fact("employee_count", 8000), *full_facts()[3:]]
    r = score(big, RULES, 1, AS_OF)
    assert r.result == "excluded"
    assert "EXCLUDED_EMPLOYEE_COUNT" in r.reason_codes
    assert r.exclusions[0]["fired"] is True and r.exclusions[0]["reason"] == "Enterprise"

    no_country = [f for f in full_facts() if f.key != "country"]
    r2 = score(no_country, RULES, 1, AS_OF)
    assert r2.result != "excluded"
    country_ex = next(e for e in r2.exclusions if e["field"] == "country")
    assert country_ex["fired"] is False and country_ex["status"] == "unchecked"
    assert {"exclusion": "country"} in [{"exclusion": m.get("exclusion")} for m in r2.missing]


def test_same_input_is_repeatable_regardless_of_order() -> None:
    facts = full_facts()
    a = score(facts, RULES, 2, AS_OF)
    shuffled = list(facts)
    random.Random(7).shuffle(shuffled)
    b = score(shuffled, RULES, 2, AS_OF)
    assert a == b
    assert a.input_hash == b.input_hash
    assert score(facts, RULES, 3, AS_OF).input_hash != a.input_hash
    assert score(facts, RULES, 2, AS_OF + timedelta(days=1)).input_hash != a.input_hash


def test_rejected_withdrawn_and_expired_facts_are_ignored() -> None:
    facts = [
        fact("job_title", "Head of Operations", status="rejected"),
        fact("industry", "Logistics", status="withdrawn"),
        fact("country", "IN", expires=datetime(2026, 11, 1, tzinfo=UTC)),
    ]
    r = score(facts, RULES, 1, AS_OF)
    assert crit(r, "role").status == "missing"
    assert crit(r, "company_fit").status == "missing"
    assert r.confidence == Decimal("0.00")


def test_verified_fact_beats_higher_confidence_unverified() -> None:
    facts = [
        fact("industry", "Construction", conf="0.95"),
        fact("industry", "Logistics", conf="0.60", status="verified"),
        fact("country", "IN"),
        fact("employee_count", 100),
    ]
    r = score(facts, RULES, 1, AS_OF)
    assert crit(r, "company_fit").status == "matched"


def test_keyword_matches_whole_words_case_insensitively() -> None:
    hit = score([fact("job_title", "Group coo, India")], RULES, 1, AS_OF)
    assert crit(hit, "role").status == "matched"
    plural = score([fact("job_title", "Heads of Operations")], RULES, 1, AS_OF)
    assert crit(plural, "role").status == "unmatched"  # only the keyword's own plural
    miss = score([fact("job_title", "Cooperative lead")], RULES, 1, AS_OF)
    assert crit(miss, "role").status == "unmatched"


def test_zero_weight_criterion_is_not_configured() -> None:
    rules = RULES.model_copy(deep=True)
    rules.weights.commercial = 0
    rules.weights.company_fit = 40
    r = score(full_facts(), rules, 1, AS_OF)
    c = crit(r, "commercial")
    assert c.status == "not_configured" and c.points == 0
    assert c.weight == 0


def test_likely_budget_is_partial_and_score_rounds_half_up() -> None:
    rules = RULES.model_copy(deep=True)
    rules.weights.commercial, rules.weights.data_confidence = 11, 4
    facts = [f for f in full_facts() if f.key != "budget_signal"]
    facts.append(fact("budget_signal", "likely"))
    r = score(facts, rules, 1, AS_OF)
    assert crit(r, "commercial").status == "partial"
    assert crit(r, "commercial").points == Decimal("5.50")
    # 30 + 25 + 15 + 15 + 5.5 + 4 x 0.80 = 93.7 -> 94
    assert r.score == 94


def test_personal_identifiers_cannot_change_the_score() -> None:
    base = score(full_facts(), RULES, 1, AS_OF)
    # The engine has no input for names, emails or phones; facts with such keys are ignored.
    extra = [*full_facts(), fact("full_name", "Someone"), fact("gender", "x")]
    assert score(extra, RULES, 1, AS_OF).score == base.score


def test_no_evidence_is_never_not_qualified_even_with_strict_rules() -> None:
    """Review C1: unearned data-confidence points are also still at stake."""
    strict = RULES.model_copy(deep=True)
    strict.qualify_threshold = 97
    assert score([], strict, 1, AS_OF).result == "needs_research"
    heavy = RULES.model_copy(deep=True)
    w = heavy.weights
    w.company_fit, w.need, w.role, w.timing, w.commercial, w.data_confidence = 30, 25, 15, 10, 0, 20
    heavy.qualify_threshold = 85
    r = score([], heavy, 1, AS_OF)
    assert r.result == "needs_research"
    assert r.missing_potential == Decimal("100")


def test_undated_timing_signal_is_not_called_stale() -> None:
    """Review M2 (re-graded): an unknown date is missing information, not a negative finding."""
    r = score([fact("timing_signal", "Hiring soon", observed=None)], RULES, 1, AS_OF)
    c = crit(r, "timing")
    assert c.status == "missing"
    assert "TIMING_STALE" not in r.reason_codes
    assert "date" in c.explanation and "not counted against" in c.explanation
    assert c.evidence  # the undated signal is still shown
