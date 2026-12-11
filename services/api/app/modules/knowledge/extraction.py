"""P3-02 safe parser boundary: parsing untrusted files happens in a separate process."""

import json
import os
import subprocess
import sys
from pathlib import Path

CLI = Path(__file__).with_name("extract_cli.py")
MAX_OUTPUT_BYTES = 5 * 1024 * 1024
DEFAULT_TIMEOUT = 30.0
_SAFE_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "TMPDIR")


class ExtractionError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def child_env() -> dict[str, str]:
    """Only harmless variables reach the parser; no database URL or API keys."""
    env = {k: os.environ[k] for k in _SAFE_ENV_KEYS if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def extract(
    path: Path, kind: str, timeout: float = DEFAULT_TIMEOUT
) -> list[tuple[int | None, str]]:
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [sys.executable, "-I", str(CLI), kind, str(path)],
            capture_output=True,
            timeout=timeout,
            env=child_env(),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractionError("EXTRACTION_TIMEOUT") from exc
    if len(proc.stdout) > MAX_OUTPUT_BYTES:
        raise ExtractionError("EXTRACTION_OUTPUT_TOO_LARGE")
    try:
        result = json.loads(proc.stdout)
    except ValueError as exc:
        raise ExtractionError("EXTRACTION_FAILED") from exc
    if proc.returncode != 0 or "error" in result:
        raise ExtractionError(str(result.get("error", "EXTRACTION_FAILED")))
    return [(page, text) for page, text in result["pages"]]
