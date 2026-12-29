#!/usr/bin/env python3
"""Build the H-DCN members user manuals (Markdown → self-contained HTML + PDF).

WHY THIS EXISTS
---------------
H-DCN staff receive two short introduction manuals: one for the ``Members_CRUD``
role (tenant-wide / regio-all) and one for the ``Members_Export`` role (always
limited to ONE region). They must read well in **Google Drive**, so each manual
is produced as:

1. a **self-contained HTML** file — inline CSS, the H-DCN logo embedded as a
   base64 data URI (no external assets, works offline). Upload it to Drive and
   open it with Google Docs: headings, lists and tables are preserved.
2. a **PDF** file — Google Drive previews PDFs natively and it prints cleanly.

The Markdown file is the SINGLE source of truth (front matter + body). Never
hand-edit the generated HTML/PDF: edit the ``.md`` and re-run this script.

USAGE (run from the repo root; the backend venv has the ``markdown`` package)
----------------------------------------------------------------------------
    cd /home/peter/projects/myAdmin && \\
      backend/.venv/bin/python scripts/onboarding/members/h-dcn/User-manuals/build-user-manuals.py

    # HTML only (no Chromium / no PDF):
    backend/.venv/bin/python .../build-user-manuals.py --skip-pdf

    # one manual only:
    backend/.venv/bin/python .../build-user-manuals.py --only members-export

The logo asset (``assets/h-dcn-logo.png``) is a committed, optimised copy of the
CloudFront-hosted H-DCN brand logo used by the tenant's mail templates:

    https://d3le4vf2nffsil.cloudfront.net/h-dcn/landing-pages/ast_01M6SJYH78GAW1H9CPANXMP1JD_h-dcn-logo.png

Refresh it (only when the brand logo changes) with, e.g.:

    curl -s -o /tmp/h-dcn-logo.png '<the URL above>' && \\
      backend/.venv/bin/python -c "from PIL import Image; \\
im=Image.open('/tmp/h-dcn-logo.png').convert('RGB'); \\
q=im.resize((240, round(im.height*240/im.width)), Image.LANCZOS) \\
     .quantize(colors=64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE); \\
q.info={}; q.save('scripts/onboarding/members/h-dcn/User-manuals/assets/h-dcn-logo.png', optimize=True)"

NOTE: dropping the embedded ICC profile (``q.info = {}``) matters — the source
PNG carries a ~385 kB profile that would otherwise bloat the HTML.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import html
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import markdown
except ImportError:  # pragma: no cover - operator feedback
    sys.exit(
        "The 'markdown' package is required to build the manuals.\n"
        "Run this script with backend/.venv/bin/python (it ships markdown)."
    )

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
LOGO_PATH = ASSETS / "h-dcn-logo.png"

#: The manuals, as (source markdown stem, role).
MANUALS: tuple[tuple[str, str], ...] = (
    ("members-crud-handleiding", "Members_CRUD"),
    ("members-export-handleiding", "Members_Export"),
)

#: Inline stylesheet. Kept intentionally boring: Google Docs' HTML import maps
#: semantic HTML (h1/h2/h3, ul/ol, table, blockquote) onto real Docs styles; the
#: CSS is for the browser view + the Chromium PDF print.
CSS = """
:root {
  --hk-orange: #ff6b0a;
  --ink: #1d1d1f;
  --muted: #6b6b6b;
  --line: #e2e2e2;
  --soft: #faf7f4;
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  font-family: -apple-system, "Segoe UI", Arial, Helvetica, sans-serif;
  color: var(--ink);
  font-size: 11pt;
  line-height: 1.55;
  background: #fff;
}
.page { max-width: 820px; margin: 0 auto; padding: 30px 30px 46px; }
header.doc { border-bottom: 4px solid var(--hk-orange); padding-bottom: 16px; margin-bottom: 18px; }
header.doc table { border: 0; margin: 0; width: 100%; }
header.doc td { border: 0; padding: 0; vertical-align: middle; }
header.doc td.logo-cell { width: 108px; }
header.doc img.logo { width: 96px; height: auto; display: block; }
.kicker { font-size: 8.5pt; letter-spacing: .16em; text-transform: uppercase; color: var(--muted); font-weight: 700; }
h1 { font-size: 21pt; line-height: 1.18; margin: 4px 0 4px; }
.subtitle { font-size: 12pt; color: #3d3d3d; margin: 0; }
.meta { margin-top: 12px; font-size: 9.5pt; color: var(--muted); }
.meta span { display: inline-block; margin-right: 14px; }
.badge { display: inline-block; background: var(--hk-orange); color: #fff; padding: 1px 8px; border-radius: 3px; font-weight: 700; font-size: 9.5pt; }
h2 { font-size: 15pt; margin: 26px 0 8px; padding-top: 8px; border-top: 1px solid var(--line); }
h3 { font-size: 12pt; margin: 18px 0 6px; }
p { margin: 6px 0; }
ul, ol { margin: 6px 0 8px 22px; padding: 0; }
li { margin: 3px 0; }
table { border-collapse: collapse; width: 100%; margin: 10px 0 14px; font-size: 9.8pt; }
th, td { border: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: var(--soft); font-weight: 700; }
code { background: #f3f3f3; padding: 1px 4px; border-radius: 3px; font-size: 9.5pt; }
a { color: #a84200; text-decoration: none; }
a:hover { text-decoration: underline; }
blockquote { margin: 10px 0; padding: 8px 12px; border-left: 4px solid var(--hk-orange); background: #fff7f1; }
blockquote p { margin: 2px 0; }
.toc { border: 1px solid var(--line); background: #fbfbfb; padding: 10px 16px; margin: 14px 0 4px; }
.toc-title { font-weight: 700; font-size: 11pt; margin-bottom: 2px; }
.toc ul { list-style: none; margin: 0; padding: 0; }
.toc ul ul { margin-left: 16px; }
.toc a { color: var(--ink); }
.toc a:hover { color: var(--hk-orange); }
footer.doc { margin-top: 28px; border-top: 1px solid var(--line); padding-top: 10px; font-size: 8.8pt; color: var(--muted); }
footer.doc p { margin: 2px 0; }
@media print {
  .page { max-width: none; padding: 0; }
  body { font-size: 10pt; line-height: 1.45; }
  h1 { font-size: 18pt; }
  .subtitle { font-size: 11pt; }
  h2 { font-size: 13.5pt; margin: 18px 0 6px; padding-top: 6px; }
  h3 { font-size: 11pt; margin: 12px 0 4px; }
  p { margin: 4px 0; }
  ul, ol { margin: 4px 0 6px 20px; }
  li { margin: 2px 0; }
  table { font-size: 8.8pt; margin: 8px 0 10px; }
  th, td { padding: 4px 6px; }
  blockquote { padding: 6px 10px; margin: 8px 0; }
  .toc { font-size: 9.2pt; padding: 8px 12px; }
  a { color: inherit; }
  h2 { break-after: avoid; }
  h3 { break-after: avoid; }
  table { break-inside: avoid; }
  blockquote { break-inside: avoid; }
}
@page { size: A4; margin: 14mm 13mm; }
""".strip()


# ---------------------------------------------------------------------------
# Front matter + markdown → HTML
# ---------------------------------------------------------------------------


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Split a leading ``---`` fenced ``key: value`` block from the body."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    block = text[3:end].strip("\n")
    body = text[end + 4 :]
    meta: dict[str, str] = {}
    for line in block.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip()
    return meta, body.lstrip("\n")


def logo_data_uri(path: Path) -> str:
    raw = path.read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def render_body(body_md: str) -> tuple[str, str]:
    """Render the markdown body; return (html, toc_html)."""
    md = markdown.Markdown(
        extensions=["tables", "attr_list", "md_in_html", "sane_lists", "toc"],
        extension_configs={"toc": {"toc_depth": "2-3", "permalink": False}},
        output_format="html5",
    )
    rendered = md.convert(body_md)
    toc_html = md.toc or ""
    placeholder = "<!-- TOC -->"
    if placeholder in rendered:
        # python-markdown's `toc` extension already wraps its list in
        # `<div class="toc">…</div>`; reuse that element (instead of nesting a
        # second .toc, which would draw a double border) and add the heading.
        inner = toc_html.strip()
        if inner.startswith('<div class="toc">') and inner.endswith("</div>"):
            inner = inner[len('<div class="toc">') : -len("</div>")].strip()
        nav = (
            '<div class="toc" aria-label="Inhoud">'
            '<div class="toc-title">Inhoud</div>'
            f"{inner}</div>"
        )
        rendered = rendered.replace(placeholder, nav, 1)
    return rendered, toc_html


def build_html(meta: dict[str, str], body_html: str, doc_date: str) -> str:
    title = html.escape(meta.get("title", "Handleiding"))
    subtitle = html.escape(meta.get("subtitle", ""))
    role = html.escape(meta.get("role", ""))
    scope = html.escape(meta.get("scope", ""))
    tenant = html.escape(meta.get("tenant", "H-DCN"))
    version = html.escape(meta.get("version", "1.0"))
    doc_month = html.escape(meta.get("date", doc_date))
    logo = logo_data_uri(LOGO_PATH)

    meta_line = " ".join(
        part
        for part in (
            f"<span><strong>Tenant:</strong> {tenant}</span>",
            f'<span><strong>Rol:</strong> <span class="badge">{role}</span></span>',
            f"<span><strong>Bereik:</strong> {scope}</span>",
            f"<span><strong>Versie:</strong> {version} · {doc_month}</span>",
        )
        if part
    )

    return f"""<!DOCTYPE html>
<html lang="nl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — {subtitle}</title>
<style>
{CSS}
</style>
</head>
<body>
<div class="page">

<header class="doc">
  <table role="presentation">
    <tr>
      <td class="logo-cell"><img class="logo" src="{logo}" alt="H-DCN — Harley-Davidson Club Nederland"></td>
      <td>
        <div class="kicker">H-DCN Ledenadministratie</div>
        <h1>{title}</h1>
        <p class="subtitle">{subtitle}</p>
      </td>
    </tr>
  </table>
  <div class="meta">{meta_line}</div>
</header>

<main>
{body_html}
</main>

<footer class="doc">
  <p><strong>H-DCN Ledenadministratie</strong> · introductiehandleiding voor de rol <strong>{role}</strong> · tenant {tenant}.</p>
  <p>Deze handleiding is een introductie. De volledige, actuele online documentatie staat op
     <a href="https://petergeers.github.io/myAdmin/docs/members/">petergeers.github.io/myAdmin/docs/members/</a>.</p>
  <p>Gegenereerd op {html.escape(doc_date)} uit <code>{html.escape(meta.get("_source", ""))}</code> — bewerk de Markdown-bron en bouw opnieuw; pas de HTML/PDF niet met de hand aan.</p>
</footer>

</div>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# PDF (headless Chromium) + validation
# ---------------------------------------------------------------------------


def find_chromium() -> str | None:
    for candidate in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def build_pdf(chromium: str, html_path: Path, pdf_path: Path) -> bool:
    """Print the HTML to PDF. Returns True on success (never raises)."""
    cmd = [
        chromium,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--virtual-time-budget=4000",
        "--user-data-dir=/tmp/hdcn-manuals-chromium",
        f"--print-to-pdf={pdf_path}",
        html_path.as_uri(),
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=180, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"  ! PDF generation failed ({exc}); the HTML is still usable.")
        return False
    if not pdf_path.exists() or pdf_path.stat().st_size < 5_000:
        stderr_tail = (result.stderr or "").strip().splitlines()[-3:]
        print(f"  ! PDF not produced (exit {result.returncode}); stderr: {' | '.join(stderr_tail)}")
        return False
    return True


def validate(html_text: str, html_path: Path) -> None:
    problems: list[str] = []
    if "data:image/png;base64," not in html_text:
        problems.append("the brand logo is not embedded")
    if "<table" not in html_text:
        problems.append("no rendered tables found")
    if "<h2" not in html_text:
        problems.append("no rendered section headings found")
    if "\ntitle:" in html_text or "<hr" in html_text:
        problems.append("front matter may have leaked into the body")
    if problems:
        raise SystemExit(f"Validation failed for {html_path.name}: " + "; ".join(problems))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-pdf", action="store_true", help="build ONLY the self-contained HTML")
    parser.add_argument("--only", default=None, help="build one manual by stem (e.g. members-export)")
    args = parser.parse_args(argv)

    if not LOGO_PATH.exists():
        print(f"Missing logo asset: {LOGO_PATH}", file=sys.stderr)
        return 2

    chromium = None if args.skip_pdf else find_chromium()
    if not args.skip_pdf and chromium is None:
        print("Chromium not found — building HTML only (see the docstring to locate it).")

    today = _dt.date.today().isoformat()
    built: list[tuple[str, str, int]] = []

    only = args.only.lower() if args.only else None

    for stem, role in MANUALS:
        # `--only` accepts the full stem (`members-export-handleiding`), the role
        # (`Members_Export`, case-insensitive) or the short stem (`members-export`).
        if only and only not in (stem, role.lower()) and not stem.startswith(only + "-"):
            continue
        source = HERE / f"{stem}.md"
        if not source.exists():
            print(f"skip {stem}: {source.name} not found")
            continue

        meta, body_md = parse_front_matter(source.read_text(encoding="utf-8"))
        meta["_source"] = source.name
        body_html, _toc = render_body(body_md)
        html_text = build_html(meta, body_html, today)
        validate(html_text, source)

        html_path = HERE / f"{stem}.html"
        html_path.write_text(html_text, encoding="utf-8")
        built.append((stem, "html", html_path.stat().st_size))

        pdf_path = HERE / f"{stem}.pdf"
        if chromium:
            if build_pdf(chromium, html_path, pdf_path):
                built.append((stem, "pdf", pdf_path.stat().st_size))
            elif pdf_path.exists():
                pdf_path.unlink()  # never leave a broken/stale PDF behind

    if not built:
        print("Nothing built.")
        return 1

    print("\nBuilt files in", HERE)
    for stem, kind, size in built:
        print(f"  {stem}.{kind:<4}  {size / 1024:8.1f} kB")
    print(
        "\nGoogle Drive: upload the .pdf (direct preview) and/or the .html"
        " (→ Open with → Google Docs for an editable document)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())