# ruff: noqa: E501
"""Render docs/WALKTHROUGH.md to a single browser-viewable docs/WALKTHROUGH.html (diagrams drawn by Mermaid from a CDN).

python -m scripts.build_walkthrough_html
"""

import re
from pathlib import Path

import markdown

REPO_ROOT = Path(__file__).resolve().parents[2]  # backend/scripts/ -> repository root
DOCS = REPO_ROOT / "docs"

CSS = """
body{font:15px/1.6 system-ui,-apple-system,Segoe UI,sans-serif;color:#1f2937;max-width:1100px;margin:24px auto;padding:0 20px}
h1{border-bottom:2px solid #e5e7eb;padding-bottom:8px} h2{margin-top:2.2em;border-bottom:1px solid #e5e7eb;padding-bottom:4px}
h3{margin-top:1.8em} table{border-collapse:collapse;margin:12px 0;font-size:14px;width:100%}
th,td{border:1px solid #d1d5db;padding:6px 9px;text-align:left;vertical-align:top} th{background:#f3f4f6}
code{background:#f3f4f6;padding:1px 5px;border-radius:4px;font-size:13px}
pre{background:#f9fafb;border:1px solid #e5e7eb;border-radius:6px;padding:12px;overflow:auto} pre code{background:none;padding:0}
pre.mermaid{background:#fff;text-align:center} blockquote{border-left:4px solid #93c5fd;margin:12px 0;padding:2px 14px;background:#eff6ff}
li.task-list-item{list-style:none} a{color:#2563eb}
"""


def slug(value: str, sep: str = "-") -> str:
    """GitHub-style heading ids, so the table of contents links work the same here and on GitHub."""
    return re.sub(r"[^\w\s-]", "", value.lower()).strip().replace(" ", sep)


def main() -> None:
    text = (DOCS / "WALKTHROUGH.md").read_text()
    text = re.sub(r"^- \[ \] ", "- &#9744; ", text, flags=re.M)  # checklist boxes
    body = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "toc"],
        extension_configs={"toc": {"slugify": slug}},
    )
    body = re.sub(
        r'<pre><code class="language-mermaid">(.*?)</code></pre>',
        lambda m: f'<pre class="mermaid">{m.group(1)}</pre>',
        body,
        flags=re.S,
    )
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Prior Authorization POC: walkthrough</title>
<style>{CSS}</style></head><body>{body}
<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs";
mermaid.initialize({{ startOnLoad: false, securityLevel: "loose" }});
// Explicit, unique ids and one diagram at a time (Mermaid's generated ids come from the clock and can collide).
let n = 0;
for (const el of document.querySelectorAll("pre.mermaid")) {{
  try {{
    const {{ svg }} = await mermaid.render(`diagram-${{++n}}`, el.textContent);
    el.innerHTML = svg;
  }} catch (e) {{ console.error("diagram failed", n, e); }}
}}
</script></body></html>"""
    (DOCS / "WALKTHROUGH.html").write_text(page)
    print(f"wrote {DOCS / 'WALKTHROUGH.html'} ({len(page) // 1024} KB, {body.count('class="mermaid"')} diagrams)")


if __name__ == "__main__":
    main()
