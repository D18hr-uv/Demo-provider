"""Extractive answers quote statements, not headings or questions echoing the query."""

from app.modules.knowledge.retrieval import _best_sentences, _terms

CHUNK = (
    "## Is there mentoring?\n\nEvery learner gets weekly mentoring.\n\n"
    "## Is job placement guaranteed?\n\n"
    "No. BrightPath offers interview preparation and career guidance but does not guarantee "
    "placement."
)


def test_headings_and_questions_are_not_answers() -> None:
    answer = _best_sentences(CHUNK, _terms("Is job placement guaranteed?"))
    assert "#" not in answer and "?" not in answer
    assert "does not guarantee placement" in answer


def test_falls_back_to_first_statement() -> None:
    assert _best_sentences("## Title\n\nPlain statement.", _terms("unrelated words")) == (
        "Plain statement."
    )
