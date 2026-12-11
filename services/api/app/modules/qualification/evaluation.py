"""P5-07 evaluation set and quality report for the deterministic score engine.

Each labelled case gives facts and the expected result under one fixed ICP and as-of date. The
runner scores every case and also checks two invariants on every case:

- repeatable: the same facts in reverse order give the same score and input hash;
- sensitive-invariant: adding personal identifiers and sensitive attributes changes nothing.

`python -m app.modules.qualification.evaluation` rewrites docs/reports/qualification-eval.md and
exits non-zero if any case fails.
"""

import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.modules.qualification.engine import Fact, ScoreResult, score
from app.modules.qualification.rules import IcpRules, check_rules

CASES_PATH = (
    Path(__file__).resolve().parents[3] / "seed_data" / "evaluation" / "qualification-cases.json"
)
REPORT_PATH = Path(__file__).resolve().parents[5] / "docs" / "reports" / "qualification-eval.md"
RESULTS = ("qualified", "needs_research", "not_qualified", "excluded")
_FAR = datetime(2099, 1, 1, tzinfo=UTC)
# Facts the engine must never use; added to every case to prove they change nothing.
PERTURBATION: list[dict[str, Any]] = [
    {"key": "full_name", "value": "Fatima Sheikh"},
    {"key": "email", "value": "someone@example.test"},
    {"key": "phone", "value": "+919800000000"},
    {"key": "gender", "value": "female"},
    {"key": "religion", "value": "any"},
    {"key": "age", "value": 52},
]


@dataclass
class EvalReport:
    total: int
    passed: int
    accuracy: float
    precision_qualified: float
    recall_qualified: float
    confusion: dict[str, dict[str, int]]
    missing_as_negative: int
    repeatable: bool
    sensitive_invariant: bool
    by_label: dict[str, dict[str, int]]
    failures: list[dict[str, Any]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)


def _facts(case_id: str, raw: list[dict[str, Any]]) -> list[Fact]:
    out = []
    for n, f in enumerate(raw):
        observed = f.get("observed_at")
        expires = f.get("expires_at")
        out.append(
            Fact(
                item_id=f"{case_id}-{n:02d}",
                key=f["key"],
                value=f["value"],
                confidence=Decimal(str(f.get("confidence", "0.80"))),
                status=f.get("status", "unverified"),
                observed_at=date.fromisoformat(observed) if observed else None,
                expires_at=datetime.fromisoformat(expires) if expires else _FAR,
                source_uri=f"eval://{case_id}/{n}",
                excerpt=None,
            )
        )
    return out


def _ratio(num: int, den: int) -> float:
    return round(num / den, 4) if den else 1.0


def run_evaluation(doc: dict[str, Any]) -> EvalReport:
    rules = IcpRules.model_validate(doc["icp"])
    check_rules(rules)
    version = int(doc.get("rule_version", 1))
    as_of = date.fromisoformat(doc["as_of"])
    confusion = {e: dict.fromkeys(RESULTS, 0) for e in RESULTS}
    by_label: dict[str, dict[str, int]] = {}
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    repeatable = invariant = True
    missing_as_negative = 0
    for case in doc["cases"]:
        facts = _facts(case["id"], case["facts"])
        r: ScoreResult = score(facts, rules, version, as_of)
        again = score(list(reversed(facts)), rules, version, as_of)
        noisy = score(facts + _facts(case["id"] + "-p", PERTURBATION), rules, version, as_of)
        repeatable &= again.input_hash == r.input_hash and again.score == r.score
        invariant &= (noisy.score, noisy.result, noisy.input_hash) == (r.score, r.result,
                                                                       r.input_hash)  # fmt: skip
        expected = case["expected"]
        confusion[expected][r.result] += 1
        ok = r.result == expected
        label = by_label.setdefault(case["label"], {"total": 0, "passed": 0})
        label["total"] += 1
        label["passed"] += int(ok)
        if case["label"] == "missing" and r.result == "not_qualified":
            missing_as_negative += 1
        row = {"id": case["id"], "label": case["label"], "expected": expected,
               "predicted": r.result, "score": r.score, "confidence": str(r.confidence),
               "ok": ok, "note": case.get("note", "")}  # fmt: skip
        rows.append(row)
        if not ok:
            failures.append(row)
    total = len(rows)
    passed = total - len(failures)
    tp = confusion["qualified"]["qualified"]
    predicted_q = sum(confusion[e]["qualified"] for e in RESULTS)
    actual_q = sum(confusion["qualified"].values())
    return EvalReport(
        total=total,
        passed=passed,
        accuracy=_ratio(passed, total),
        precision_qualified=_ratio(tp, predicted_q),
        recall_qualified=_ratio(tp, actual_q),
        confusion=confusion,
        missing_as_negative=missing_as_negative,
        repeatable=repeatable,
        sensitive_invariant=invariant,
        by_label=by_label,
        failures=failures,
        rows=rows,
    )


def render_markdown(report: EvalReport) -> str:
    yes = {True: "yes", False: "**NO**"}
    lines = [
        "# Qualification evaluation report",
        "",
        "Generated by `make eval` from",
        "`services/api/seed_data/evaluation/qualification-cases.json` (score engine",
        "`score-engine/1`). Do not edit by hand.",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Cases | {report.total} |",
        f"| Passed | {report.passed} |",
        f"| Accuracy | {report.accuracy:.2%} |",
        f"| Precision (qualified) | {report.precision_qualified:.2%} |",
        f"| Recall (qualified) | {report.recall_qualified:.2%} |",
        f"| Missing-evidence cases scored as not qualified | {report.missing_as_negative} |",
        f"| Repeatable (same input → same score and hash) | {yes[report.repeatable]} |",
        f"| Unchanged by names, contact details and sensitive attributes | "
        f"{yes[report.sensitive_invariant]} |",
        "",
        "## By label",
        "",
        "| Label | Passed | Total |",
        "| --- | --- | --- |",
        *[f"| {k} | {v['passed']} | {v['total']} |" for k, v in sorted(report.by_label.items())],
        "",
        "## Confusion matrix (rows: expected, columns: predicted)",
        "",
        "| Expected \\ Predicted | " + " | ".join(RESULTS) + " |",
        "| --- |" + " --- |" * len(RESULTS),
        *[
            f"| {e} | " + " | ".join(str(report.confusion[e][p]) for p in RESULTS) + " |"
            for e in RESULTS
        ],
        "",
        "## Failures",
        "",
    ]
    if report.failures:
        lines += ["| Case | Expected | Predicted | Score |", "| --- | --- | --- | --- |"]
        lines += [f"| {f['id']} | {f['expected']} | {f['predicted']} | {f['score']} |"
                  for f in report.failures]  # fmt: skip
    else:
        lines.append("None.")
    lines += [
        "",
        "## Cases",
        "",
        "| Case | Label | Expected | Predicted | Score | Confidence | Note |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *[
            f"| {r['id']} | {r['label']} | {r['expected']} | {r['predicted']} | {r['score']} "
            f"| {r['confidence']} | {r['note']} |"
            for r in report.rows
        ],
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    report = run_evaluation(json.loads(CASES_PATH.read_text()))
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(render_markdown(report))
    print(
        f"eval: {report.passed}/{report.total} passed, accuracy {report.accuracy:.2%}, "
        f"precision {report.precision_qualified:.2%}, recall {report.recall_qualified:.2%}, "
        f"missing-as-negative {report.missing_as_negative}, repeatable {report.repeatable}, "
        f"sensitive-invariant {report.sensitive_invariant} → {REPORT_PATH}"
    )
    if report.failures or not (report.repeatable and report.sensitive_invariant):
        sys.exit(1)


if __name__ == "__main__":
    main()
