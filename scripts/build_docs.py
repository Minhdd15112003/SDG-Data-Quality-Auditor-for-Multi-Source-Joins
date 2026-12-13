"""Sinh trang web HTML tĩnh từ các tài liệu Markdown trong docs/.

Chạy: python scripts/build_docs.py
Kết quả: static/*.html — vừa mở trực tiếp static/index.html bằng trình duyệt, vừa được
Streamlit phục vụ tại /app/static/index.html cho màn "6. Tài liệu" (st.iframe).
Sơ đồ Mermaid cần Internet để tải thư viện từ CDN.
"""

from __future__ import annotations

import html
import re
import sys
import zipfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "static"  # thư mục Streamlit phục vụ tại /app/static/

# (file nguồn, file html, tiêu đề trên menu)
PAGES = [
    ("README.md", "index.html", "Tổng quan"),
    ("01-chuc-nang-va-demo.md", "01-chuc-nang-va-demo.html", "Chức năng & demo"),
    ("02-kien-truc.md", "02-kien-truc.html", "Kiến trúc"),
    ("03-user-flow.md", "03-user-flow.html", "User flow"),
    ("04-responsible-ai.md", "04-responsible-ai.html", "Responsible AI"),
    ("05-huong-dan-test.md", "05-huong-dan-test.html", "Hướng dẫn test"),
]

CSS = """
:root {
  --bg: #f6f7f9; --card: #ffffff; --ink: #1c2430; --muted: #5b6572;
  --line: #dfe4ea; --accent: #0b6bcb; --accent-soft: #e8f1fb;
  --code-bg: #f2f4f7; --warn: #8a5a00;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--bg); color: var(--ink);
  font-family: "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  line-height: 1.65; font-size: 16px;
}
.layout { display: grid; grid-template-columns: 260px minmax(0, 1fr); min-height: 100vh; }
nav.side {
  position: sticky; top: 0; align-self: start; height: 100vh; overflow-y: auto;
  background: #101a26; color: #cfd8e3; padding: 24px 18px; border-right: 1px solid #0a121b;
}
nav.side .brand { font-weight: 700; color: #fff; font-size: 17px; margin-bottom: 4px; }
nav.side .sub { color: #8fa0b3; font-size: 12.5px; margin-bottom: 20px; }
nav.side a {
  display: block; color: #cfd8e3; text-decoration: none; padding: 9px 12px;
  border-radius: 8px; margin-bottom: 3px; font-size: 14.5px;
}
nav.side a:hover { background: #1b2a3a; color: #fff; }
nav.side a.active { background: var(--accent); color: #fff; font-weight: 600; }
nav.side .group { color: #7d8ea1; font-size: 11.5px; letter-spacing: .08em;
  text-transform: uppercase; margin: 20px 12px 8px; }
main { padding: 40px 48px 80px; }
article {
  max-width: 960px; margin: 0 auto; background: var(--card);
  border: 1px solid var(--line); border-radius: 14px; padding: 40px 48px;
  box-shadow: 0 8px 28px rgba(16, 26, 38, .05);
}
h1, h2, h3, h4 { line-height: 1.3; }
h1 { font-size: 30px; margin: 0 0 20px; }
h2 { font-size: 23px; margin: 34px 0 12px; padding-top: 10px; border-top: 1px solid var(--line); }
h3 { font-size: 18.5px; margin: 24px 0 8px; }
h4 { font-size: 16px; margin: 20px 0 6px; }
p { margin: 10px 0; }
a { color: var(--accent); }
ul, ol { padding-left: 26px; margin: 10px 0; }
li { margin: 5px 0; }
ul li::marker { color: var(--accent); }
code {
  background: var(--code-bg); border: 1px solid var(--line); border-radius: 5px;
  padding: 1px 5px; font-size: 13.5px;
  font-family: "Cascadia Code", Consolas, "Courier New", monospace;
}
pre {
  background: #0f1720; color: #e6edf3; padding: 16px 18px; border-radius: 10px;
  overflow-x: auto; font-size: 13.5px; line-height: 1.55;
}
pre code { background: transparent; border: 0; color: inherit; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 14.5px; display: block; overflow-x: auto; }
th, td { border: 1px solid var(--line); padding: 8px 11px; text-align: left; vertical-align: top; }
th { background: var(--accent-soft); }
tr:nth-child(even) td { background: #fafbfc; }
blockquote {
  margin: 16px 0; padding: 12px 18px; border-left: 4px solid var(--accent);
  background: var(--accent-soft); border-radius: 0 8px 8px 0; color: #23384f;
}
blockquote p { margin: 4px 0; }
.mermaid {
  background: #fff; border: 1px solid var(--line); border-radius: 10px;
  padding: 14px; margin: 18px 0; text-align: center; overflow-x: auto;
}
footer.note { max-width: 960px; margin: 18px auto 0; color: var(--muted); font-size: 12.5px; text-align: center; }
.pager { max-width: 960px; margin: 22px auto 0; display: flex; justify-content: space-between; gap: 12px; font-size: 14px; }
.pager a { text-decoration: none; background: var(--card); border: 1px solid var(--line);
  border-radius: 8px; padding: 9px 14px; }
@media (max-width: 900px) {
  .layout { grid-template-columns: 1fr; }
  nav.side { position: static; height: auto; }
  main { padding: 20px 14px 50px; }
  article { padding: 24px 18px; }
}
@media print {
  nav.side, .pager, footer.note { display: none; }
  body { background: #fff; }
  .layout { display: block; }
  article { border: 0; box-shadow: none; padding: 0; max-width: none; }
  pre { white-space: pre-wrap; }
}
"""

TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} – SDG 17 Data Quality</title>
<style>{css}</style>
</head>
<body>
<div class="layout">
<nav class="side">
  <div class="brand">SDG 17 · Data Quality</div>
  <div class="sub">Tài liệu đồ án · Responsible AI</div>
  <div class="group">Tài liệu</div>
  {nav}
</nav>
<main>
<article>
{content}
</article>
{pager}
<footer class="note">Sinh tự động từ Markdown bằng <code>scripts/build_docs.py</code>.
Sơ đồ cần Internet để tải thư viện Mermaid.</footer>
</main>
</div>
{mermaid}
</body>
</html>
"""

MERMAID_BLOCK = re.compile(
    r'<pre><code class="language-mermaid">(.*?)</code></pre>', re.DOTALL)


def _unescape(text: str) -> str:
    return (text.replace("&amp;", "&").replace("&lt;", "<")
            .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))


def _rewrite_links(text: str) -> str:
    known = {src: dst for src, dst, _ in PAGES}
    for src, dst in known.items():
        text = text.replace(f'href="{src}"', f'href="{dst}"')
        text = text.replace(f'href="./{src}"', f'href="{dst}"')
    text = text.replace('href="../README.md"', 'href="index.html"')
    return text


def _nav(active: str) -> str:
    parts = []
    for _, dst, label in PAGES:
        cls = ' class="active"' if dst == active else ""
        parts.append(f'<a href="{dst}"{cls}>{html.escape(label)}</a>')
    return "\n  ".join(parts)


def _pager(index: int) -> str:
    links = []
    if index > 0:
        _, prev_dst, prev_label = PAGES[index - 1]
        links.append(f'<a href="{prev_dst}">← {html.escape(prev_label)}</a>')
    else:
        links.append("<span></span>")
    if index + 1 < len(PAGES):
        _, next_dst, next_label = PAGES[index + 1]
        links.append(f'<a href="{next_dst}">{html.escape(next_label)} →</a>')
    return '<div class="pager">' + "".join(links) + "</div>"


def _write_bundle() -> Path:
    """Gói các file Markdown nguồn của site thành một file zip để tải về."""
    names = [src for src, _, _ in PAGES]
    target = OUT / "tai-lieu.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in names:
            path = DOCS / name
            if path.exists():
                bundle.write(path, arcname=name)
    return target


def build() -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"])
    for index, (src, dst, _) in enumerate(PAGES):
        path = DOCS / src
        if not path.exists():
            print(f"[bỏ qua] thiếu {path}")
            continue
        md.reset()
        body = md.convert(path.read_text(encoding="utf-8"))
        has_mermaid = MERMAID_BLOCK.search(body) is not None
        body = MERMAID_BLOCK.sub(lambda m: '<div class="mermaid">'
                                 + _unescape(m.group(1)) + "</div>", body)
        body = _rewrite_links(body)
        title_match = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.DOTALL)
        title = re.sub("<[^>]+>", "", title_match.group(1)) if title_match else dst
        mermaid_js = ""
        if has_mermaid:
            mermaid_js = (
                '<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>\n'
                '<script>mermaid.initialize({ startOnLoad: true, theme: "neutral",'
                ' flowchart: { htmlLabels: true } });</script>'
            )
        page = TEMPLATE.format(
            title=html.escape(title), css=CSS, nav=_nav(dst), content=body,
            pager=_pager(index), mermaid=mermaid_js,
        )
        target = OUT / dst
        target.write_text(page, encoding="utf-8")
        written.append(target)
        print(f"[ok] {target.relative_to(ROOT)}")

    leftover_links = set()
    for target in written:
        for href in re.findall(r'href="([^"#]+?\.md(?:#[^"]*)?)"', target.read_text(encoding="utf-8")):
            leftover_links.add(href)
    if leftover_links:
        print("[cảnh báo] còn liên kết .md chưa đổi:", ", ".join(sorted(leftover_links)))
    bundle = _write_bundle()
    print(f"[ok] {bundle.relative_to(ROOT)} ({len(PAGES)} tài liệu)")
    print(f"Xong: {len(written)} trang trong {OUT.relative_to(ROOT)}")
    return written


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    build()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
