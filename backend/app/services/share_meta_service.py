from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Optional

from fastapi import Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.services.share_service import build_share_origin, is_expired

_DEFAULT_TITLE = "One工作台"
_DEFAULT_DESC = "One工作台 · 企业级 AI 分析成果分享"
_NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}


def strip_markdown_summary(text: str, max_len: int = 80) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"\[\[RGONE_CHART:[^\]]+\]\]", " ", text)
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", cleaned)
    cleaned = re.sub(r"(?m)^\s{0,3}(?:#{1,6}\s*|>\s*|[-*+]\s+|\d+\.\s+)", "", cleaned)
    cleaned = re.sub(r"[*_~|`]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def resolve_share_html_template() -> Optional[Path]:
    root = Path(__file__).resolve().parent.parent.parent.parent
    for candidate in (
        root / "frontend" / "dist" / "index.html",
        root / "frontend" / "index.html",
    ):
        if candidate.is_file():
            return candidate
    return None


def _inject_meta_into_html(raw_html: str, *, title: str, description: str, og_image: str) -> str:
    safe_title = html.escape(title, quote=True)
    safe_desc = html.escape(description, quote=True)
    safe_img = html.escape(og_image, quote=True)

    meta_block = (
        f'<title>{safe_title}</title>\n'
        f'    <meta name="description" content="{safe_desc}" />\n'
        f'    <meta property="og:title" content="{safe_title}" />\n'
        f'    <meta property="og:description" content="{safe_desc}" />\n'
        f'    <meta property="og:image" content="{safe_img}" />'
    )

    cleaned = re.sub(
        r'<meta\s+[^>]*?(?:name=["\']description["\']|property=["\']og:(?:title|description|image)["\'])[^>]*?/?>\s*',
        "",
        raw_html,
        flags=re.IGNORECASE,
    )
    if re.search(r"<title>[\s\S]*?</title>", cleaned, flags=re.IGNORECASE):
        return re.sub(r"<title>[\s\S]*?</title>", lambda _: meta_block, cleaned, count=1, flags=re.IGNORECASE)
    if re.search(r"</head>", cleaned, flags=re.IGNORECASE):
        return re.sub(r"</head>", lambda _: f"    {meta_block}\n  </head>", cleaned, count=1, flags=re.IGNORECASE)
    return f"{meta_block}\n{cleaned}"


def render_share_ssr_html(short_code: str, request: Request, db: Session) -> HTMLResponse:
    row = db.query(SharedSnapshot).filter(SharedSnapshot.short_code == short_code).first()
    origin = build_share_origin(request)
    og_image = f"{origin}/share-logo.png"

    title = _DEFAULT_TITLE
    description = _DEFAULT_DESC

    if row and not row.is_revoked and not is_expired(row):
        title = (row.title or _DEFAULT_TITLE).strip() or _DEFAULT_TITLE
        raw_desc = (row.description or "").strip()
        if row.access_scope == "login":
            description = raw_desc or "请登录 One工作台 查看完整 AI 分析内容"
        elif raw_desc:
            description = raw_desc
        else:
            md_text = ""
            try:
                payload = json.loads(row.payload_json)
                if isinstance(payload, dict):
                    md_text = str(payload.get("markdown") or "")
            except Exception:
                md_text = ""
            description = strip_markdown_summary(md_text, 80) or _DEFAULT_DESC

    tpl_path = resolve_share_html_template()
    if tpl_path is not None:
        raw_html = tpl_path.read_text(encoding="utf-8")
    else:
        raw_html = (
            '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8" />'
            "<title>One工作台</title></head><body><div id=\"app\"></div></body></html>"
        )

    rendered = _inject_meta_into_html(
        raw_html,
        title=title,
        description=description,
        og_image=og_image,
    )
    return HTMLResponse(content=rendered, headers=_NO_CACHE_HEADERS)
