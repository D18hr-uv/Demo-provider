"""FR-LEAD-008/009 deterministic weighted score engine.

Pure function of (facts, rules, rule version, as-of date): no database, no clock, no randomness,
no model calls. Missing evidence earns no points but is reported as missing (and as the points
still at stake) — it is never treated as a negative finding. Only the closed fact vocabulary is
read; any other fact is ignored, so personal identifiers and sensitive attributes cannot affect
the result.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.modules.qualification.rules import CRITERIA, IcpRules
from app.modules.research.vocabulary import FACT_KEYS

ENGINE_VERSION = "score-engine/1"
SCALE = 100
_CENT = Decimal("0.01")
_BUDGET = {"confirmed": Decimal(1), "likely": Decimal("0.5"), "none": Decimal(0)}
_LABELS = {
    "company_fit": "Company fit",
    "need": "Stated need",
    "role": "Decision-maker relevance",
    "timing": "Intent / timing",
    "commercial": "Budget / commercial fit",
    "data_confidence": "Data confidence",
}
_FACTS_FOR = {
    "company_fit": ["industry", "country", "employee_count"],
    "need": ["stated_need"],
    "role": ["job_title"],
    "timing": ["timing_signal"],
    "commercial": ["budget_signal"],
}


@dataclass(frozen=True)
class Fact:
    item_id: str
    key: str
    value: Any
    confidence: Decimal
    status: str
    observed_at: date | None
    expires_at: datetime
    source_uri: str
    excerpt: str | None
    retrieved_at: datetime | None = None  # shown with evidence; not part of the input hash


@dataclass
class Criterion:
    code: str
    label: str
    weight: int
    sub_score: Decimal
    points: Decimal
    status: str  # matched | partial | unmatched | missing | not_configured | computed
    explanation: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    missing_weight: Decimal = Decimal(0)


@dataclass
class ScoreResult:
    score: int
    scale: int
    confidence: Decimal
    result: str
    criteria: list[Criterion]
    missing: list[dict[str, Any]]
    reason_codes: list[str]
    exclusions: list[dict[str, Any]]
    missing_potential: Decimal
    rule_version: int
    engine_version: str
    as_of: date
    input_hash: str
    evidence_hash: str


def _usable(facts: list[Fact], as_of: date) -> dict[str, list[Fact]]:
    by_key: dict[str, list[Fact]] = {}
    for f in facts:
        if f.key not in FACT_KEYS or f.status in ("rejected", "withdrawn"):
            continue
        if f.expires_at.date() < as_of:
            continue
        by_key.setdefault(f.key, []).append(f)
    for key, items in by_key.items():
        # verified first, then higher confidence, then most recently observed, then id
        items.sort(
            key=lambda f: (
                0 if f.status == "verified" else 1,
                -f.confidence,
                -(f.observed_at.toordinal() if f.observed_at else 0),
                f.item_id,
            )
        )
        by_key[key] = items
    return by_key


def _evidence(f: Fact) -> dict[str, Any]:
    return {
        "item_id": f.item_id,
        "fact_key": f.key,
        "value": f.value,
        "source_uri": f.source_uri,
        "observed_at": f.observed_at.isoformat() if f.observed_at else None,
        "retrieved_at": f.retrieved_at.isoformat() if f.retrieved_at else None,
        "excerpt": f.excerpt,
        "confidence": str(f.confidence),
        "status": f.status,
    }


def _phrase_hit(text: str, keywords: list[str]) -> str | None:
    hay = text.casefold()
    for kw in keywords:
        if re.search(r"(?<!\w)" + re.escape(kw.casefold()) + r"(?:s|es)?(?!\w)", hay):
            return kw
    return None


def _status(sub: Decimal, missing: bool) -> str:
    if sub == 1:
        return "matched"
    if sub == 0 and not missing:
        return "unmatched"
    return "partial"


def _company_fit(rules: IcpRules, facts: dict[str, list[Fact]], weight: int) -> Criterion:
    fit = rules.company_fit
    checks: list[tuple[str, Fact | None, bool]] = []
    if fit.industries:
        f = facts.get("industry", [None])[0]
        hit = f is not None and str(f.value).casefold() in {i.casefold() for i in fit.industries}
        checks.append(("industry", f, hit))
    if fit.countries:
        f = facts.get("country", [None])[0]
        checks.append(("country", f, f is not None and f.value in fit.countries))
    if fit.employee_min is not None or fit.employee_max is not None:
        f = facts.get("employee_count", [None])[0]
        ok = f is not None
        if f is not None and fit.employee_min is not None:
            ok = ok and f.value >= fit.employee_min
        if f is not None and fit.employee_max is not None:
            ok = ok and f.value <= fit.employee_max
        checks.append(("employee_count", f, ok))
    present = [c for c in checks if c[1] is not None]
    missing = [c for c in checks if c[1] is None]
    matched = [c for c in present if c[2]]
    sub = Decimal(len(matched)) / Decimal(len(checks))
    missing_w = Decimal(weight) * Decimal(len(missing)) / Decimal(len(checks))
    if not present:
        return _missing_criterion("company_fit", weight)
    parts = [f"{name.replace('_', ' ')} {'matches' if hit else 'does not match'}"
             for name, _, hit in present]  # fmt: skip
    if missing:
        parts.append("no evidence yet for " + ", ".join(n.replace("_", " ") for n, _, _ in missing)
                     + " (not counted against this lead)")  # fmt: skip
    return Criterion(
        code="company_fit",
        label=_LABELS["company_fit"],
        weight=weight,
        sub_score=sub,
        points=Decimal(weight) * sub,
        status=_status(sub, bool(missing)),
        explanation="; ".join(parts).capitalize() + ".",
        evidence=[_evidence(f) for _, f, _ in present if f is not None],
        missing_weight=missing_w,
    )


def _missing_criterion(code: str, weight: int) -> Criterion:
    facts = ", ".join(k.replace("_", " ") for k in _FACTS_FOR[code])
    return Criterion(
        code=code,
        label=_LABELS[code],
        weight=weight,
        sub_score=Decimal(0),
        points=Decimal(0),
        status="missing",
        explanation=f"No evidence about {facts} yet — not counted against this lead.",
        missing_weight=Decimal(weight),
    )


def _keyword(code: str, key: str, keywords: list[str], facts: dict[str, list[Fact]],
             weight: int) -> Criterion:  # fmt: skip
    items = facts.get(key, [])
    if not items:
        return _missing_criterion(code, weight)
    for f in items:
        kw = _phrase_hit(str(f.value), keywords)
        if kw is not None:
            return Criterion(code, _LABELS[code], weight, Decimal(1), Decimal(weight), "matched",
                             f"“{f.value}” matches “{kw}”.", [_evidence(f)])  # fmt: skip
    return Criterion(code, _LABELS[code], weight, Decimal(0), Decimal(0), "unmatched",
                     f"“{items[0].value}” matches none of: {', '.join(keywords)}.",
                     [_evidence(items[0])])  # fmt: skip


def _timing(rules: IcpRules, facts: dict[str, list[Fact]], weight: int, as_of: date) -> Criterion:
    items = facts.get("timing_signal", [])
    if not items:
        return _missing_criterion("timing", weight)
    window = rules.timing.window_days
    for f in items:
        if f.observed_at is not None and (as_of - f.observed_at).days <= window:
            return Criterion("timing", _LABELS["timing"], weight, Decimal(1), Decimal(weight),
                             "matched", f"Recent signal ({f.observed_at.isoformat()}): {f.value}.",
                             [_evidence(f)])  # fmt: skip
    dated = [f for f in items if f.observed_at is not None]
    if not dated:
        return Criterion("timing", _LABELS["timing"], weight, Decimal(0), Decimal(0), "missing",
                         "The timing signal has no date yet, so its recency is unknown — not "
                         "counted against this lead.", [_evidence(items[0])],
                         missing_weight=Decimal(weight))  # fmt: skip
    f = max(dated, key=lambda x: (x.observed_at, x.item_id))
    when = f.observed_at.isoformat() if f.observed_at else ""
    return Criterion("timing", _LABELS["timing"], weight, Decimal(0), Decimal(0), "unmatched",
                     f"Latest signal is from {when}, older than {window} days.",
                     [_evidence(f)])  # fmt: skip


def _commercial(facts: dict[str, list[Fact]], weight: int) -> Criterion:
    items = facts.get("budget_signal", [])
    if not items:
        return _missing_criterion("commercial", weight)
    f = items[0]
    sub = _BUDGET[str(f.value)]
    return Criterion("commercial", _LABELS["commercial"], weight, sub, Decimal(weight) * sub,
                     _status(sub, False), f"Budget signal: {f.value}.", [_evidence(f)])  # fmt: skip


def _not_configured(code: str) -> Criterion:
    return Criterion(code, _LABELS[code], 0, Decimal(0), Decimal(0), "not_configured",
                     "Not used by this ICP (weight 0).")  # fmt: skip


def _exclusions(rules: IcpRules, facts: dict[str, list[Fact]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ex in rules.exclusions:
        f = facts.get(ex.field, [None])[0]
        if f is None:
            out.append({"field": ex.field, "op": ex.op, "value": ex.value, "reason": ex.reason,
                        "fired": False, "status": "unchecked", "evidence": None})  # fmt: skip
            continue
        if ex.op == "in":
            values = {str(v).casefold() for v in ex.value} if isinstance(ex.value, list) else set()
            fired = str(f.value).casefold() in values
        elif ex.op == "gt":
            fired = int(f.value) > int(ex.value)  # type: ignore[arg-type]
        else:
            fired = int(f.value) < int(ex.value)  # type: ignore[arg-type]
        out.append({"field": ex.field, "op": ex.op, "value": ex.value, "reason": ex.reason,
                    "fired": fired, "status": "checked", "evidence": _evidence(f)})  # fmt: skip
    return out


def _fact_rows(facts: dict[str, list[Fact]]) -> list[list[Any]]:
    return sorted(
        (
            [
                f.item_id,
                f.key,
                f.value,
                str(f.confidence),
                f.status == "verified",
                f.observed_at.isoformat() if f.observed_at else None,
            ]  # fmt: skip
            for items in facts.values()
            for f in items
        ),
        key=lambda row: json.dumps(row, sort_keys=True, default=str),
    )


def _digest(canon: dict[str, Any]) -> str:
    raw = json.dumps(canon, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def evidence_hash(facts: list[Fact], as_of: date) -> str:
    """Hash of the usable evidence alone; differs when a fact is added, changed or reviewed."""
    return _digest({"facts": _fact_rows(_usable(facts, as_of))})


def _hash(facts: dict[str, list[Fact]], rules: IcpRules, rule_version: int, as_of: date) -> str:
    canon = {
        "engine": ENGINE_VERSION,
        "rule_version": rule_version,
        "rules": rules.model_dump(mode="json"),
        "as_of": as_of.isoformat(),
        "facts": _fact_rows(facts),
    }
    return _digest(canon)


def score(facts: list[Fact], rules: IcpRules, rule_version: int, as_of: date) -> ScoreResult:
    usable = _usable(facts, as_of)
    w = rules.weights
    built: dict[str, Criterion] = {}
    for code in CRITERIA[:-1]:
        weight = getattr(w, code)
        if weight == 0:
            built[code] = _not_configured(code)
        elif code == "company_fit":
            built[code] = _company_fit(rules, usable, weight)
        elif code == "need":
            built[code] = _keyword("need", "stated_need", rules.need.keywords, usable, weight)
        elif code == "role":
            built[code] = _keyword("role", "job_title", rules.role.title_keywords, usable, weight)
        elif code == "timing":
            built[code] = _timing(rules, usable, weight, as_of)
        else:
            built[code] = _commercial(usable, weight)

    # data confidence: weighted evidence coverage x mean confidence of the evidence used
    configured = [c for c in built.values() if c.weight > 0]
    total_w = sum((Decimal(c.weight) for c in configured), Decimal(0))
    covered = sum((Decimal(c.weight) - c.missing_weight for c in configured), Decimal(0))
    used: dict[str, Decimal] = {}
    for c in configured:
        for ev in c.evidence:
            used[ev["item_id"]] = Decimal(ev["confidence"])
    coverage = covered / total_w if total_w else Decimal(0)
    mean = sum(used.values(), Decimal(0)) / len(used) if used else Decimal(0)
    dc_sub = (coverage * mean).quantize(_CENT, ROUND_HALF_UP)
    dc_w = w.data_confidence
    if dc_w > 0:
        pct = int((coverage * 100).quantize(Decimal(1), ROUND_HALF_UP))
        avg = mean.quantize(_CENT, ROUND_HALF_UP)
        built["data_confidence"] = Criterion(
            "data_confidence",
            _LABELS["data_confidence"],
            dc_w,
            dc_sub,
            Decimal(dc_w) * dc_sub,
            "computed",
            f"Evidence covers {pct}% of the weighted criteria with average confidence {avg}.",
        )
    else:
        built["data_confidence"] = _not_configured("data_confidence")

    criteria = [built[c] for c in CRITERIA]
    total = sum((c.points for c in criteria), Decimal(0))
    potential = sum((c.missing_weight for c in criteria), Decimal(0))
    # Missing evidence also holds back data-confidence points: count them as still at stake so
    # a lead is never "not qualified" only because evidence has not been found yet.
    potential += Decimal(dc_w) * (1 - coverage)
    final = int(total.quantize(Decimal(1), ROUND_HALF_UP))
    exclusions = _exclusions(rules, usable)

    reasons: list[str] = []
    for c in criteria:
        if c.status == "not_configured":
            continue
        if c.code == "timing" and c.status == "unmatched":
            reasons.append("TIMING_STALE")
        elif c.status != "computed":
            reasons.append(f"{c.code.upper()}_{c.status.upper()}")
    fired = [e for e in exclusions if e["fired"]]
    reasons += [f"EXCLUDED_{e['field'].upper()}" for e in fired]
    if fired:
        result = "excluded"
    elif final >= rules.qualify_threshold:
        result = "qualified"
    elif total + potential >= rules.qualify_threshold:
        result = "needs_research"
    else:
        result = "not_qualified"
    reasons.append(result.upper())
    if result in ("needs_research", "not_qualified"):
        reasons.append("BELOW_THRESHOLD")

    missing: list[dict[str, Any]] = [
        {"criterion": c.code, "facts": _FACTS_FOR[c.code],
         "weight_at_stake": str(c.missing_weight.quantize(_CENT, ROUND_HALF_UP))}
        for c in criteria if c.missing_weight > 0
    ]  # fmt: skip
    missing += [{"exclusion": e["field"], "reason": e["reason"]}
                for e in exclusions if e["status"] == "unchecked"]  # fmt: skip
    for c in criteria:
        c.points = c.points.quantize(_CENT, ROUND_HALF_UP)
        c.sub_score = c.sub_score.quantize(Decimal("0.0001"), ROUND_HALF_UP)
    return ScoreResult(
        score=final,
        scale=SCALE,
        confidence=dc_sub,
        result=result,
        criteria=criteria,
        missing=missing,
        reason_codes=reasons,
        exclusions=exclusions,
        missing_potential=potential.quantize(_CENT, ROUND_HALF_UP),
        rule_version=rule_version,
        engine_version=ENGINE_VERSION,
        as_of=as_of,
        input_hash=_hash(usable, rules, rule_version, as_of),
        evidence_hash=evidence_hash(facts, as_of),
    )
