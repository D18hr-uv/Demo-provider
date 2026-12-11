"""FR-LEAD-008 ICP rules: weights, criteria and explicit hard exclusions (fact vocabulary only)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.errors import AppError
from app.modules.research.vocabulary import FACT_KEYS, SENSITIVE_FIELDS

Keyword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Country = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z]{2}$")
]
Weight = Annotated[int, Field(ge=0, le=100)]
CRITERIA = ("company_fit", "need", "role", "timing", "commercial", "data_confidence")
TEXT_FIELDS = frozenset({"industry", "country", "company_domain", "job_title", "budget_signal"})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Weights(_Strict):
    company_fit: Weight = 30
    need: Weight = 25
    role: Weight = 15
    timing: Weight = 15
    commercial: Weight = 10
    data_confidence: Weight = 5


class CompanyFit(_Strict):
    industries: list[Keyword] = Field(default_factory=list, max_length=50)
    countries: list[Country] = Field(default_factory=list, max_length=50)
    employee_min: Annotated[int, Field(ge=0)] | None = None
    employee_max: Annotated[int, Field(ge=0)] | None = None

    @model_validator(mode="after")
    def _ordered(self) -> "CompanyFit":
        lo, hi = self.employee_min, self.employee_max
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("employee_min must not exceed employee_max")
        return self


class Role(_Strict):
    title_keywords: list[Keyword] = Field(default_factory=list, max_length=50)


class Need(_Strict):
    keywords: list[Keyword] = Field(default_factory=list, max_length=50)


class Timing(_Strict):
    window_days: Annotated[int, Field(ge=1, le=730)] = 180


class Exclusion(_Strict):
    field: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    op: Literal["in", "lt", "gt"]
    value: list[Keyword] | int
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class IcpRules(_Strict):
    weights: Weights = Field(default_factory=Weights)
    company_fit: CompanyFit = Field(default_factory=CompanyFit)
    role: Role = Field(default_factory=Role)
    need: Need = Field(default_factory=Need)
    timing: Timing = Field(default_factory=Timing)
    exclusions: list[Exclusion] = Field(default_factory=list, max_length=20)
    qualify_threshold: Annotated[int, Field(ge=1, le=100)] = 60


class IcpSave(IcpRules):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] = (
        "Ideal customer profile"
    )


def _refuse(code: str, message: str, field: str) -> AppError:
    return AppError(code, message, 422, [{"code": code, "field": field, "message": message}])


def check_rules(rules: IcpRules) -> None:
    """Semantic checks pydantic cannot express; raises AppError with a specific code."""
    total = sum(getattr(rules.weights, c) for c in CRITERIA)
    if total != 100:
        raise _refuse("WEIGHTS_INVALID", f"Weights must add up to 100 (they add up to {total}).",
                      "weights")  # fmt: skip
    fit = rules.company_fit
    configured = {
        "company_fit": bool(fit.industries or fit.countries)
        or fit.employee_min is not None
        or fit.employee_max is not None,
        "role": bool(rules.role.title_keywords),
        "need": bool(rules.need.keywords),
    }
    for criterion, ok in configured.items():
        if getattr(rules.weights, criterion) > 0 and not ok:
            raise _refuse("CRITERION_NOT_CONFIGURED",
                          f"'{criterion}' has a weight but nothing to match; add values or set "
                          "its weight to 0.", criterion)  # fmt: skip
    for n, ex in enumerate(rules.exclusions):
        where = f"exclusions[{n}].field"
        name = ex.field.lower()
        if name in SENSITIVE_FIELDS:
            raise _refuse("SENSITIVE_ATTRIBUTE",
                          f"'{ex.field}' is a sensitive attribute and cannot be used for scoring.",
                          where)  # fmt: skip
        if name not in FACT_KEYS:
            raise _refuse("RULE_FIELD_NOT_ALLOWED",
                          f"'{ex.field}' is not a field rules can use.", where)  # fmt: skip
        numeric = name == "employee_count"
        if numeric != (ex.op in ("lt", "gt")) or numeric != isinstance(ex.value, int):
            raise _refuse("EXCLUSION_INVALID",
                          "Use 'lt'/'gt' with a number for employee_count, and 'in' with a list "
                          "of values for text fields.", f"exclusions[{n}]")  # fmt: skip
        if name not in TEXT_FIELDS and not numeric:
            raise _refuse("EXCLUSION_INVALID",
                          f"'{ex.field}' is free text and cannot be an exclusion.",
                          f"exclusions[{n}]")  # fmt: skip
        ex.field = name
