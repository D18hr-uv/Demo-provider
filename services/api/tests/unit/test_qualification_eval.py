"""P5-07: evaluation set and quality report for the score engine."""

import json

from app.modules.qualification import evaluation

ICP = {
    "company_fit": {"industries": ["Logistics"], "countries": ["IN"]},
    "role": {"title_keywords": ["COO"]},
    "need": {"keywords": ["approval"]},
    "qualify_threshold": 60,
}
GOOD = [
    {"key": "industry", "value": "Logistics"},
    {"key": "country", "value": "IN"},
    {"key": "job_title", "value": "COO"},
    {"key": "stated_need", "value": "approval chaos"},
    {"key": "timing_signal", "value": "hiring", "observed_at": "2026-11-01"},
    {"key": "budget_signal", "value": "confirmed"},
]


def _doc(cases):  # type: ignore[no-untyped-def]
    return {"as_of": "2026-12-01", "rule_version": 1, "icp": ICP, "cases": cases}


def test_report_counts_precision_recall_and_failures() -> None:
    doc = _doc(
        [
            {"id": "p1", "label": "positive", "expected": "qualified", "facts": GOOD},
            # labelled qualified but the evidence only supports needs_research -> a miss
            {"id": "p2", "label": "positive", "expected": "qualified", "facts": GOOD[:2]},
            {"id": "m1", "label": "missing", "expected": "needs_research", "facts": []},
            {
                "id": "n1",
                "label": "negative",
                "expected": "not_qualified",
                "facts": [
                    {"key": "industry", "value": "Media"},
                    {"key": "country", "value": "US"},
                    {"key": "job_title", "value": "Intern"},
                    {"key": "stated_need", "value": "nothing"},
                    {"key": "timing_signal", "value": "old", "observed_at": "2020-01-01"},
                    {"key": "budget_signal", "value": "none"},
                ],
            },
        ]
    )
    report = evaluation.run_evaluation(doc)
    assert report.total == 4 and report.passed == 3
    assert report.accuracy == 0.75
    assert report.precision_qualified == 1.0
    assert report.recall_qualified == 0.5
    assert report.confusion["qualified"]["needs_research"] == 1
    assert [f["id"] for f in report.failures] == ["p2"]
    assert report.missing_as_negative == 0
    assert report.repeatable is True
    assert report.sensitive_invariant is True


def test_missing_case_scored_negative_is_counted() -> None:
    doc = _doc(
        [
            {
                "id": "m-bad",
                "label": "missing",
                "expected": "needs_research",
                "facts": [
                    {"key": "industry", "value": "Media"},
                    {"key": "country", "value": "US"},
                    {"key": "job_title", "value": "Intern"},
                    {"key": "stated_need", "value": "nothing"},
                    {"key": "timing_signal", "value": "old", "observed_at": "2020-01-01"},
                    {"key": "budget_signal", "value": "none"},
                ],
            }
        ]
    )
    report = evaluation.run_evaluation(doc)
    assert report.missing_as_negative == 1


def test_markdown_report_lists_metrics_and_failures() -> None:
    doc = _doc([{"id": "p2", "label": "positive", "expected": "qualified", "facts": GOOD[:2]}])
    md = evaluation.render_markdown(evaluation.run_evaluation(doc))
    assert "# Qualification evaluation report" in md
    assert "Precision (qualified)" in md and "Recall (qualified)" in md
    assert "p2" in md and "needs_research" in md


def test_committed_evaluation_set_passes() -> None:
    doc = json.loads(evaluation.CASES_PATH.read_text())
    labels = {c["label"] for c in doc["cases"]}
    assert len(doc["cases"]) >= 24
    assert labels >= {"positive", "negative", "missing", "excluded", "stale"}
    report = evaluation.run_evaluation(doc)
    assert report.failures == []
    assert report.accuracy == 1.0
    assert report.missing_as_negative == 0
    assert report.repeatable and report.sensitive_invariant


def test_committed_report_is_current() -> None:
    doc = json.loads(evaluation.CASES_PATH.read_text())
    expected = evaluation.render_markdown(evaluation.run_evaluation(doc))
    assert evaluation.REPORT_PATH.read_text() == expected
