"""P11 review C1: scripts/investor-run.sh must run on a clean, committed tree."""

import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "investor-run.sh"


def test_runs_on_a_clean_tree_and_writes_the_summary(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts" / "investor-run.sh")
    git = ["git", "-C", str(tmp_path), "-c", "user.email=t@example.test", "-c", "user.name=t"]
    subprocess.run([*git[:3], "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "init"], check=True)
    # Zero runs: exercises everything except the browser.
    r = subprocess.run(
        ["bash", str(tmp_path / "scripts" / "investor-run.sh"), "0"],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    summary = (tmp_path / "docs/investor/evidence/run-summary.md").read_text()
    assert "uncommitted" not in summary
    assert "0 of 0 consecutive clean runs passed" in summary
