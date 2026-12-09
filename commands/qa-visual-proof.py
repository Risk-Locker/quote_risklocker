"""Permanent visual proof generator and Design 2 Preview-vs-PDF parity checker.

Supports:
  - render-pdf-png: Render any PDF page crisply to PNG via PyMuPDF.
  - side-by-side: Combine NOW vs SHOULD BE images with a third DIFF highlight panel.
  - design2-parity: Capture Design 2 Preview HTML and Chromium PDF via Playwright on local server.
  - verify-company-logos: Check active insurer company logos on local backend & UI.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any
from urllib.parse import urlparse

import fitz
import httpx
from PIL import Image, ImageChops, ImageDraw, ImageStat

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def normalize_local_url(raw_url: str) -> str:
    url = (raw_url or "").strip().rstrip("/")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in LOCAL_HOSTS:
        raise RuntimeError(
            f"Safety block: qa-visual-proof.py only targets localhost (got '{raw_url}')."
        )
    return url


def render_pdf_page_to_png(pdf_path: Path, out_png: Path, page_num: int = 1, target_width: int = 794) -> dict[str, Any]:
    doc = fitz.open(str(pdf_path))
    try:
        total_pages = len(doc)
        if page_num < 1 or page_num > total_pages:
            raise ValueError(f"Page {page_num} out of range (1..{total_pages}) for {pdf_path.name}")
        page = doc[page_num - 1]
        zoom = float(target_width) / max(float(page.rect.width), 1.0)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        pix.save(str(out_png))
        return {"pdf_pages": total_pages, "width": pix.width, "height": pix.height, "out_png": str(out_png)}
    finally:
        doc.close()


def side_by_side_compare(
    now_path: Path,
    should_be_path: Path,
    out_path: Path,
    title: str = "Visual Comparison",
    now_label: str = "NOW (Actual)",
    should_label: str = "SHOULD BE (Expected)",
) -> dict[str, Any]:
    """Generate a 3-panel comparison PNG (NOW | SHOULD BE | DIFFERENCE) and return similarity stats."""
    img_now = Image.open(now_path).convert("RGB")
    img_should = Image.open(should_be_path).convert("RGB")

    w = max(img_now.width, img_should.width)
    h = max(img_now.height, img_should.height)

    def _pad(im: Image.Image) -> Image.Image:
        if im.size == (w, h):
            return im
        canvas = Image.new("RGB", (w, h), (255, 255, 255))
        canvas.paste(im, (0, 0))
        return canvas

    p_now = _pad(img_now)
    p_should = _pad(img_should)

    diff = ImageChops.difference(p_now, p_should)
    gray_diff = diff.convert("L")
    # Highlight changed pixels (threshold > 12 to ignore trivial antialiasing noise)
    mask = gray_diff.point(lambda v: 255 if v > 12 else 0)
    stat = ImageStat.Stat(mask)
    diff_pixels = int(round((stat.mean[0] / 255.0) * w * h))
    total_pixels = w * h
    diff_ratio = diff_pixels / max(total_pixels, 1)
    similarity_pct = round((1.0 - diff_ratio) * 100.0, 3)

    # Create tinted diff panel: faded NOW base + bright red diff highlight
    faded = Image.blend(p_should, Image.new("RGB", (w, h), (255, 255, 255)), 0.55)
    red_overlay = Image.new("RGB", (w, h), (235, 38, 38))
    diff_panel = Image.composite(red_overlay, faded, mask)

    header_h = 56
    gap = 12
    total_w = w * 3 + gap * 4
    total_h = header_h + h + gap * 2
    board = Image.new("RGB", (total_w, total_h), (244, 246, 250))
    draw = ImageDraw.Draw(board)

    draw.text((gap, 10), f"{title} | Match: {similarity_pct:.2f}% ({diff_pixels:,} changed px)", fill=(15, 23, 42))
    panels = [
        (gap, now_label, p_now),
        (gap * 2 + w, should_label, p_should),
        (gap * 3 + w * 2, f"DIFFERENCE ({diff_ratio * 100:.2f}% diff)", diff_panel),
    ]
    for x, lbl, panel in panels:
        draw.text((x, 32), lbl, fill=(51, 65, 85))
        board.paste(panel, (x, header_h))
        draw.rectangle([x - 1, header_h - 1, x + w, header_h + h], outline=(203, 213, 225), width=1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(str(out_path))
    return {
        "similarity_pct": similarity_pct,
        "diff_ratio": round(diff_ratio, 6),
        "diff_pixels": diff_pixels,
        "total_pixels": total_pixels,
        "width": w,
        "height": h,
        "out_path": str(out_path),
    }


def _login_api(client: httpx.Client, api_url: str, email: str, password: str) -> dict[str, str]:
    resp = client.post(
        f"{api_url}/api/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": api_url},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Login failed ({resp.status_code}): {resp.text[:300]}")
    csrf = client.cookies.get("risklocker_csrf") or ""
    headers = {"Origin": api_url}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def cmd_render_pdf_png(args: argparse.Namespace) -> int:
    res = render_pdf_page_to_png(Path(args.pdf).resolve(), Path(args.out).resolve(), args.page, args.width)
    print(json.dumps(res, indent=2))
    return 0


def cmd_side_by_side(args: argparse.Namespace) -> int:
    res = side_by_side_compare(
        Path(args.now).resolve(),
        Path(args.should_be).resolve(),
        Path(args.out).resolve(),
        title=args.title,
    )
    print(json.dumps(res, indent=2))
    return 0


def cmd_design2_parity(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    api_url = normalize_local_url(args.api_url)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        csrf_headers = _login_api(client, api_url, args.email, args.password)
        ws_resp = client.get(f"{api_url}/api/sessions/{args.session_id}/workspace")
        if ws_resp.status_code != 200:
            raise RuntimeError(f"Workspace fetch failed ({ws_resp.status_code}): {ws_resp.text[:250]}")
        ws = ws_resp.json()
        draft_rev = int((ws.get("draft") or {}).get("revision") or 1)

        prev_resp = client.post(
            f"{api_url}/api/sessions/{args.session_id}/preview-render",
            json={"draft_revision": draft_rev},
            headers=csrf_headers,
        )
        if prev_resp.status_code != 200:
            raise RuntimeError(f"Preview render failed ({prev_resp.status_code}): {prev_resp.text[:250]}")
        preview_url = prev_resp.json()["preview_url"]
        full_preview_url = f"{api_url}/api{preview_url}"

        ver_resp = client.post(
            f"{api_url}/api/sessions/{args.session_id}/versions",
            json={"draft_revision": draft_rev},
            headers={**csrf_headers, "Idempotency-Key": f"qa-parity-{args.session_id}-{draft_rev}"},
        )
        if ver_resp.status_code not in {200, 202}:
            raise RuntimeError(f"PDF version trigger failed ({ver_resp.status_code}): {ver_resp.text[:250]}")
        ver_data = ver_resp.json()
        version_id = (ver_data.get("version") or {}).get("id")
        if not version_id and ver_data.get("job"):
            job_id = ver_data["job"]["id"]
            for _ in range(60):
                jr = client.get(f"{api_url}/api/jobs/{job_id}")
                jdata = jr.json()
                state = str((jdata.get("job") or jdata).get("state") or "")
                if state == "completed":
                    res_obj = (jdata.get("job") or jdata).get("result") or {}
                    version_id = res_obj.get("version_id") or (res_obj.get("version") or {}).get("id")
                    break
                if state in {"failed", "cancelled"}:
                    raise RuntimeError(f"PDF render job {job_id} ended in state '{state}': {jdata}")
                time.sleep(1.0)
        if not version_id:
            raise RuntimeError("Could not obtain generated version_id for Design 2 parity check.")

        pdf_resp = client.get(f"{api_url}/api/versions/{version_id}/pdf")
        if pdf_resp.status_code != 200:
            raise RuntimeError(f"PDF download failed ({pdf_resp.status_code})")
        pdf_path = out_dir / f"{args.session_id}_design2.pdf"
        pdf_path.write_bytes(pdf_resp.content)

        # Transfer auth cookies into Playwright browser context
        cookies_for_pw = [
            {
                "name": c.name,
                "value": c.value,
                "url": api_url,
            }
            for c in client.cookies.jar
        ]

    pdf_png = out_dir / f"{args.session_id}_pdf_page1.png"
    pdf_info = render_pdf_page_to_png(pdf_path, pdf_png, page_num=1, target_width=794)

    preview_png = out_dir / f"{args.session_id}_preview.png"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 794, "height": 1123})
        context.add_cookies(cookies_for_pw)
        page = context.new_page()
        page.goto(full_preview_url, wait_until="networkidle")
        page.wait_for_timeout(400)
        dom_metrics = page.evaluate("""() => {
            const imgs = Array.from(document.querySelectorAll('img'));
            const brokenImgs = imgs.filter(i => !i.complete || i.naturalWidth === 0).map(i => i.src || i.alt || 'img');
            return {
                docWidth: document.documentElement.scrollWidth,
                docHeight: document.documentElement.scrollHeight,
                imgCount: imgs.length,
                brokenImgs
            };
        }""")
        page.screenshot(path=str(preview_png), full_page=True)
        browser.close()

    diff_png = out_dir / f"{args.session_id}_parity_diff.png"
    cmp_res = side_by_side_compare(
        preview_png,
        pdf_png,
        diff_png,
        title=f"Design 2 Preview vs PDF ({args.session_id})",
        now_label="NOW (HTML Preview)",
        should_label="SHOULD BE (Chromium PDF Page 1)",
    )
    verdict = {
        "session_id": args.session_id,
        "pdf_pages": pdf_info["pdf_pages"],
        "dom_metrics": dom_metrics,
        "comparison": cmp_res,
        "passed": (pdf_info["pdf_pages"] == 1 and len(dom_metrics["brokenImgs"]) == 0),
    }
    (out_dir / f"{args.session_id}_parity.json").write_text(json.dumps(verdict, indent=2), encoding="utf-8")
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["passed"] else 1


def cmd_verify_company_logos(args: argparse.Namespace) -> int:
    from playwright.sync_api import sync_playwright

    api_url = normalize_local_url(args.api_url)
    fe_url = normalize_local_url(args.frontend_url)
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        _login_api(client, api_url, args.email, args.password)
        comp_resp = client.get(f"{api_url}/api/companies")
        if comp_resp.status_code != 200:
            raise RuntimeError(f"GET /api/companies failed ({comp_resp.status_code})")
        companies = comp_resp.json().get("companies") or comp_resp.json()
        cookies_for_pw = [{"name": c.name, "value": c.value, "url": fe_url} for c in client.cookies.jar]
        if api_url != fe_url:
            cookies_for_pw.extend([{"name": c.name, "value": c.value, "url": api_url} for c in client.cookies.jar])

    shot_path = out_dir / "companies_logos_screen.png"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        context.add_cookies(cookies_for_pw)
        page = context.new_page()
        page.goto(f"{fe_url}/companies", wait_until="networkidle")
        page.wait_for_timeout(600)
        img_report = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('img')).map(im => ({
                alt: im.alt || '',
                src: im.currentSrc || im.src || '',
                complete: im.complete,
                naturalWidth: im.naturalWidth
            }));
        }""")
        page.screenshot(path=str(shot_path), full_page=True)
        browser.close()

    broken_ui_imgs = [im for im in img_report if (not im["complete"] or im["naturalWidth"] == 0)]
    missing_db = [c.get("slug") for c in companies if not c.get("logo_asset_id")]
    result = {
        "total_companies": len(companies),
        "missing_db_logo_asset_id": missing_db,
        "ui_img_count": len(img_report),
        "broken_ui_imgs": broken_ui_imgs,
        "screenshot": str(shot_path),
    }
    (out_dir / "companies_logos_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 1 if (missing_db or broken_ui_imgs) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="RiskLocker visual proof and Design 2 parity tool.")
    sub = parser.add_subparsers(dest="command", required=True)

    p1 = sub.add_parser("render-pdf-png")
    p1.add_argument("--pdf", required=True)
    p1.add_argument("--out", required=True)
    p1.add_argument("--page", type=int, default=1)
    p1.add_argument("--width", type=int, default=794)
    p1.set_defaults(func=cmd_render_pdf_png)

    p2 = sub.add_parser("side-by-side")
    p2.add_argument("--now", required=True)
    p2.add_argument("--should-be", required=True)
    p2.add_argument("--out", required=True)
    p2.add_argument("--title", default="Visual Comparison")
    p2.set_defaults(func=cmd_side_by_side)

    p3 = sub.add_parser("design2-parity")
    p3.add_argument("--api-url", default="http://127.0.0.1:8000")
    p3.add_argument("--email", required=True)
    p3.add_argument("--password", required=True)
    p3.add_argument("--session-id", required=True)
    p3.add_argument("--out-dir", default=".qc-tmp/qa-runs/visual-proof")
    p3.set_defaults(func=cmd_design2_parity)

    p4 = sub.add_parser("verify-company-logos")
    p4.add_argument("--api-url", default="http://127.0.0.1:8000")
    p4.add_argument("--frontend-url", default="http://127.0.0.1:3000")
    p4.add_argument("--email", required=True)
    p4.add_argument("--password", required=True)
    p4.add_argument("--out-dir", default=".qc-tmp/qa-runs/visual-proof")
    p4.set_defaults(func=cmd_verify_company_logos)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
