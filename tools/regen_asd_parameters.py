"""Regenerate docs/asd_literature/parameters.md from src/asd_disint/parameters.py."""

from pathlib import Path

from asd_disint.parameters import render_parameters_markdown

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "asd_literature" / "parameters.md"
OUT.write_text(render_parameters_markdown(), encoding="utf-8")
print(f"Wrote {OUT} ({OUT.stat().st_size} bytes)")
