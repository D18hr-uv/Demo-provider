"""Write docs/investor/capability-matrix.md from the capability registry."""

from pathlib import Path

from app.core.capabilities import render_markdown

ROOT = Path(__file__).resolve().parents[1]
(ROOT / "docs/investor/capability-matrix.md").write_text(render_markdown())
print("wrote docs/investor/capability-matrix.md")
