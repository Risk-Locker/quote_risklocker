"""Pure zero-XSS Markdown-to-HTML converter and standalone Swiss-monochrome page renderer."""

from __future__ import annotations

import html
import re


def _render_inline(txt: str) -> str:
    esc = html.escape(txt)
    esc = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)
    esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
    esc = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", esc)
    return re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]+)\)",
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
        esc,
    )


def _render_table(table_buf: list[str]) -> list[str]:
    rows: list[tuple[bool, list[str]]] = []
    for idx, raw_r in enumerate(table_buf):
        cells = [c.strip() for c in raw_r.strip().strip("|").split("|")]
        if idx == 1 and all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
            continue
        rows.append((idx == 0, cells))
    if not rows:
        return []
    out = ["<table>"]
    for is_hdr, cells in rows:
        tag = "th" if is_hdr else "td"
        out.append("<tr>" + "".join(f"<{tag}>{_render_inline(c)}</{tag}>" for c in cells) + "</tr>")
    out.append("</table>")
    return out


def _flush_state(out: list[str], table_buf: list[str], in_list: bool) -> tuple[list[str], bool]:
    if table_buf:
        out.extend(_render_table(table_buf))
    if in_list:
        out.append("</ul>")
    return [], False


def _close_list(out: list[str], in_list: bool) -> bool:
    if in_list:
        out.append("</ul>")
    return False


def _emit_markdown_block(stripped: str, out: list[str], in_list: bool) -> bool:
    hdr_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
    if hdr_match:
        in_list = _close_list(out, in_list)
        lvl = len(hdr_match.group(1))
        out.append(f"<h{lvl}>{_render_inline(hdr_match.group(2))}</h{lvl}>")
        return in_list
    if re.match(r"^[-*]\s+", stripped):
        if not in_list:
            out.append("<ul>")
        item = re.sub(r"^[-*]\s+", "", stripped)
        item = re.sub(r"^\[[xX]\]\s*", "✅ ", item)
        item = re.sub(r"^\[\s\]\s*", "⬜ ", item)
        out.append(f"<li>{_render_inline(item)}</li>")
        return True
    in_list = _close_list(out, in_list)
    out.append("<hr/>" if re.match(r"^-{3,}$", stripped) else f"<p>{_render_inline(stripped)}</p>")
    return in_list


def markdown_to_semantic_html(md_text: str) -> str:
    """Convert Markdown text deterministically into escaped, semantic HTML."""
    lines = (md_text or "").replace("\r\n", "\n").split("\n")
    out, in_code, in_list, table_buf = [], False, False, []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            table_buf, in_list = _flush_state(out, table_buf, in_list)
            in_code = not in_code
            out.append("<pre><code>" if in_code else "</code></pre>")
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if "|" in line and stripped.startswith("|"):
            in_list = _close_list(out, in_list)
            table_buf.append(line)
            continue
        if table_buf:
            out.extend(_render_table(table_buf))
            table_buf = []
        in_list = _close_list(out, in_list) if not stripped else _emit_markdown_block(stripped, out, in_list)
    _flush_state(out, table_buf, in_list)
    if in_code:
        out.append("</code></pre>")
    return "\n".join(out)


def render_standalone_markdown_page(
    *,
    title: str,
    md_text: str,
    download_url: str,
    portal_label: str = "RiskLocker Document",
) -> str:
    """Render a standalone Swiss-monochrome HTML reader page for `.md` artifacts."""
    body_html = markdown_to_semantic_html(md_text)
    safe_title = html.escape(title or "Document.md")
    safe_portal = html.escape(portal_label or "RiskLocker Document")
    safe_dl = html.escape(download_url)
    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        "<meta charset=\"utf-8\" />\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />\n"
        f"<title>{safe_title} — {safe_portal}</title>\n<style>\n"
        "  :root { color-scheme: light; }\n"
        "  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, \"Segoe UI\", Inter, sans-serif; background: #f6f6f8; color: #111114; line-height: 1.6; }\n"
        "  .topbar { position: sticky; top: 0; z-index: 10; background: #ffffff; border-bottom: 1px solid #e4e4e7; padding: 10px 20px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }\n"
        "  .brand { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: #71717a; }\n"
        "  .title { font-weight: 700; font-size: 13.5px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }\n"
        "  .actions { display: flex; gap: 8px; }\n"
        "  .btn { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 6px; font-size: 12px; font-weight: 600; text-decoration: none; cursor: pointer; border: 1px solid #d4d4d8; background: #fff; color: #111114; }\n"
        "  .btn-primary { background: #111114; color: #fff; border-color: #111114; }\n"
        "  .paper { max-width: 880px; margin: 28px auto 64px; background: #ffffff; border: 1px solid #e4e4e7; border-radius: 10px; padding: 36px 44px; box-shadow: 0 2px 10px rgba(0,0,0,0.03); }\n"
        "  h1 { font-size: 24px; margin-top: 0; border-bottom: 1px solid #e4e4e7; padding-bottom: 10px; }\n"
        "  h2 { font-size: 18px; margin-top: 26px; } h3 { font-size: 15px; margin-top: 20px; }\n"
        "  p, ul { margin: 10px 0; font-size: 14px; } ul { padding-left: 22px; } li { margin: 4px 0; }\n"
        "  code { background: #f4f4f5; border: 1px solid #e4e4e7; border-radius: 4px; padding: 1px 5px; font-size: 12.5px; }\n"
        "  pre { background: #111114; color: #f4f4f5; padding: 14px 16px; border-radius: 8px; overflow-x: auto; font-size: 12.5px; }\n"
        "  pre code { background: transparent; border: 0; color: inherit; padding: 0; }\n"
        "  table { width: 100%; border-collapse: collapse; margin: 16px 0; font-size: 13px; }\n"
        "  th, td { border: 1px solid #e4e4e7; padding: 7px 10px; text-align: left; } th { background: #fafafa; font-weight: 700; }\n"
        "  hr { border: 0; border-top: 1px solid #e4e4e7; margin: 22px 0; }\n"
        "  @media print { .topbar { display: none; } .paper { border: 0; box-shadow: none; margin: 0; padding: 0; } }\n"
        "</style>\n</head>\n<body>\n"
        f"  <div class=\"topbar\"><div><div class=\"brand\">{safe_portal}</div><div class=\"title\">{safe_title}</div></div>"
        f"<div class=\"actions\"><button class=\"btn\" onclick=\"window.print()\">Print / Save PDF</button>"
        f"<a class=\"btn btn-primary\" href=\"{safe_dl}\">Download .md</a></div></div>\n"
        f"  <main class=\"paper\">{body_html}</main>\n</body>\n</html>"
    )
