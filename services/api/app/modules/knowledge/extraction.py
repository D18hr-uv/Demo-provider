"""P3-02 safe parser boundary: parsing untrusted files happens in a separate process.

The child limits its own memory, CPU time and output size (see extract_cli.py); output goes to
a temporary file, so the API process never buffers more than the cap.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CLI = Path(__file__).with_name("extract_cli.py")
MAX_OUTPUT_BYTES = 5 * 1024 * 1024
DEFAULT_TIMEOUT = 30.0
_SAFE_ENV_KEYS = ("PATH", "LANG", "LC_ALL", "TMPDIR")

Pages = list[tuple[int | None, str]]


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
    path: Path,
    kind: str,
    timeout: float = DEFAULT_TIMEOUT,
    max_output: int = MAX_OUTPUT_BYTES,
) -> Pages:
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
                [
                    sys.executable,
                    "-I",
                    str(CLI),
                    kind,
                    str(path),
                    str(max_output),
                    str(int(timeout) + 1),
                ],
                stdout=out,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                env=child_env(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ExtractionError("EXTRACTION_TIMEOUT") from exc
        size = out.seek(0, os.SEEK_END)
        if size > max_output:
            raise ExtractionError("EXTRACTION_OUTPUT_TOO_LARGE")
        out.seek(0)
        raw = out.read()
    try:
        result = json.loads(raw)
    except ValueError as exc:
        raise ExtractionError("EXTRACTION_FAILED") from exc
    if proc.returncode != 0 or "error" in result:
        raise ExtractionError(str(result.get("error", "EXTRACTION_FAILED")))
    return [(page, text) for page, text in result["pages"]]
