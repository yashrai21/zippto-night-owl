"""Combine every report into one document: reports/full_report.md and reports/full_report.pdf.

    python -m src.full_report        (run after `python -m src.pipeline`)

The PDF is the 1-page CFO memo followed by the other reports, rendered with Chromium (Playwright).
Needs the dev extras: markdown, pypdf, playwright.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
REPO_URL = "https://github.com/yashrai21/zippto-night-owl"

SECTIONS = [  # (file, title used in the table of contents)
    ("business_analysis.md", "Business analysis"),
    ("data_quality_report.md", "Data quality & cleaning"),
    ("ai_judgment.md", "AI judgment"),
]

CSS = """
@page { size: A4; margin: 16mm 15mm; }
body { font-family: 'Helvetica Neue', Arial, sans-serif; font-size: 10pt; line-height: 1.45; color: #0F172A; }
h1 { font-size: 17pt; margin: 0 0 6pt; } h2 { font-size: 13pt; margin: 14pt 0 4pt; border-bottom: 1px solid #E2E8F0; padding-bottom: 2pt; }
h3 { font-size: 11pt; margin: 10pt 0 3pt; } p, li { margin: 3pt 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0; font-size: 8.6pt; page-break-inside: auto; }
th, td { border: 1px solid #E2E8F0; padding: 3pt 5pt; text-align: left; vertical-align: top; }
th { background: #F1F5F9; } tr { page-break-inside: avoid; }
code { font-family: Menlo, Consolas, monospace; font-size: 8.4pt; background: #F1F5F9; padding: 0 2pt; border-radius: 2pt; }
pre { background: #F1F5F9; padding: 6pt; border-radius: 4pt; white-space: pre-wrap; font-size: 8.2pt; }
.section { page-break-before: always; } .cover h1 { font-size: 22pt; } .muted { color: #64748B; }
a { color: #1D5FB0; text-decoration: none; }
"""


def _demote(md: str) -> str:
    """Push every heading one level down so each report's title becomes an h2 under the combined h1."""
    return re.sub(r"^(#{1,5}) ", lambda m: "#" + m.group(1) + " ", md, flags=re.M)


def build_markdown() -> str:
    parts = [
        "# Zippto Night Owl: full report",
        "",
        "Are late-night orders making or losing money? One document with every report from this project. "
        f"Code, SQL and dashboard: [{REPO_URL}]({REPO_URL}).",
        "",
        "**Contents**",
        "",
        "1. CFO memo (one page): [`reports/cfo_memo.pdf`](cfo_memo.pdf), first page of the PDF version",
    ]
    parts += [f"{i}. {title}" for i, (_, title) in enumerate(SECTIONS, start=2)]
    for fname, _ in SECTIONS:
        parts += ["", "---", "", _demote((REPORTS / fname).read_text(encoding="utf-8")).strip()]
    return "\n".join(parts) + "\n"


def build_pdf(md_text: str, out_pdf: Path) -> None:
    import markdown
    from pypdf import PdfReader, PdfWriter

    blocks = md_text.split("\n---\n")
    html_parts = [f"<div class='cover'>{markdown.markdown(blocks[0], extensions=['tables'])}</div>"]
    html_parts += [f"<div class='section'>{markdown.markdown(b, extensions=['tables', 'fenced_code'])}</div>"
                   for b in blocks[1:]]
    html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>{''.join(html_parts)}</body></html>"

    with tempfile.TemporaryDirectory() as tmp:
        html_path, body_pdf = Path(tmp) / "report.html", Path(tmp) / "body.pdf"
        html_path.write_text(html, encoding="utf-8")
        js = (
            "const { chromium } = require('playwright');"
            "(async () => { const b = await chromium.launch(); const p = await b.newPage();"
            f"await p.goto('file://{html_path}'); await p.pdf({{ path: '{body_pdf}', format: 'A4', printBackground: true,"
            "displayHeaderFooter: true, headerTemplate: '<span></span>',"
            "footerTemplate: \"<div style='font-size:7pt;width:100%;text-align:center;color:#64748B'>"
            "Zippto Night Owl · full report · <span class=pageNumber></span>/<span class=totalPages></span></div>\","
            "margin: { top: '16mm', bottom: '16mm', left: '15mm', right: '15mm' } }); await b.close(); })();"
        )
        subprocess.run(["node", "-e", js], check=True)

        writer = PdfWriter()
        for src in (REPORTS / "cfo_memo.pdf", body_pdf):
            for page in PdfReader(str(src)).pages:
                writer.add_page(page)
        with open(out_pdf, "wb") as fh:
            writer.write(fh)


def main() -> None:
    md_text = build_markdown()
    (REPORTS / "full_report.md").write_text(md_text, encoding="utf-8")
    build_pdf(md_text, REPORTS / "full_report.pdf")
    print("wrote reports/full_report.md and reports/full_report.pdf")


if __name__ == "__main__":
    main()
