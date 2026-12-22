"""Regenerate the README's water-model section from tabpore.ingress_notes (run from the repository root)."""
from pathlib import Path

from tabpore.ingress_notes import as_markdown

p = Path("README.md")
s = p.read_text(encoding="utf-8")
a = s.index("<!-- ingress-notes:start")
a = s.index("-->", a) + 4
b = s.index("<!-- ingress-notes:end -->")
p.write_text(s[:a] + as_markdown(level=2) + s[b:], encoding="utf-8")
print("README section regenerated")
