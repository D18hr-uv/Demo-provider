"""Shared field validators."""

from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BeforeValidator


def _email(value: str) -> str:
    try:
        # test_environment allows reserved domains such as example.test for synthetic data.
        result = validate_email(value, check_deliverability=False, test_environment=True)
    except EmailNotValidError as exc:
        raise ValueError("Enter a valid email address.") from exc
    return result.normalized.lower()


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


Email = Annotated[str, BeforeValidator(_strip), AfterValidator(_email)]
