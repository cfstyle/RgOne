from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from backend.app.core.config import BASE_DIR, settings
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.services.share_meta_service import strip_markdown_summary
from backend.app.services.share_service import is_expired

COVER_WIDTH = 1068
COVER_HEIGHT = 455
_VALID_SHORT_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "\U0001F1E6-\U0001F1FF"
    "\u200d"
    "]+",
    flags=re.UNICODE,
)

_FONT_PATH = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "NotoSansSC-Bold.ttf"

_PALETTES: Tuple[Dict[str, Tuple[int, ...]], ...] = (
    # 1. 曜石白（经典 Studio Minimal）
    {
        "bg_start": (250, 250, 251),
        "bg_end": (236, 239, 243),
        "accent": (31, 31, 31),
        "pill_bg": (255, 255, 255, 235),
        "pill_border": (209, 213, 219, 220),
        "grid": (15, 23, 42, 12),
        "glow": (31, 31, 31, 14),
    },
    # 2. 银灰云（冷静数据感）
    {
        "bg_start": (248, 250, 252),
        "bg_end": (233, 238, 245),
        "accent": (51, 65, 85),
        "pill_bg": (255, 255, 255, 235),
        "pill_border": (203, 213, 225, 220),
        "grid": (30, 41, 59, 12),
        "glow": (71, 85, 105, 16),
    },
    # 3. 暖宣白（商务简报感）
    {
        "bg_start": (250, 249, 247),
        "bg_end": (239, 236, 231),
        "accent": (41, 37, 36),
        "pill_bg": (255, 255, 255, 235),
        "pill_border": (214, 211, 209, 220),
        "grid": (41, 37, 36, 11),
        "glow": (87, 83, 78, 14),
    },
    # 4. 青岚白（金融稳健感）
    {
        "bg_start": (246, 250, 249),
        "bg_end": (230, 240, 237),
        "accent": (30, 58, 52),
        "pill_bg": (255, 255, 255, 235),
        "pill_border": (191, 214, 207, 220),
        "grid": (20, 58, 52, 12),
        "glow": (30, 58, 52, 15),
    },
)


def _strip_emoji(text: str) -> str:
    cleaned = _EMOJI_RE.sub("", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if _FONT_PATH.is_file():
        return ImageFont.truetype(str(_FONT_PATH), size=size)
    return ImageFont.load_default()


def _truncate_line(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont, max_width: float) -> str:
    if not text or draw.textlength(text, font=font) <= max_width:
        return text
    ellipsis = "…"
    budget = max(max_width - draw.textlength(ellipsis, font=font), 0.0)
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(text[:mid], font=font) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ellipsis


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: float,
    max_lines: int = 2,
) -> List[str]:
    cleaned = _strip_emoji(text)
    if not cleaned:
        return []
    lines: List[str] = []
    idx = 0
    total = len(cleaned)
    while idx < total and len(lines) < max_lines:
        if len(lines) == max_lines - 1:
            lines.append(_truncate_line(draw, cleaned[idx:].lstrip(), font, max_width))
            break
        lo, hi = idx + 1, total
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if draw.textlength(cleaned[idx:mid], font=font) <= max_width:
                lo = mid
            else:
                hi = mid - 1
        end = lo
        if end < total:
            # 英文词尽量在空格处断行
            space_pos = cleaned.rfind(" ", idx + 1, end + 1)
            if space_pos > idx + 4 and cleaned[end - 1].isascii() and cleaned[end].isascii():
                end = space_pos
        lines.append(cleaned[idx:end].rstrip())
        idx = end
        while idx < total and cleaned[idx] == " ":
            idx += 1
    return lines


def _build_gradient_bg(start: Tuple[int, int, int], end: Tuple[int, int, int]) -> Image.Image:
    grad = Image.new("RGB", (COVER_WIDTH, COVER_HEIGHT))
    draw = ImageDraw.Draw(grad)
    span = max(COVER_WIDTH + COVER_HEIGHT - 2, 1)
    for y in range(COVER_HEIGHT):
        t_y = y / span
        row_t = t_y + 0.5 * (COVER_WIDTH / span)
        r = int(start[0] + (end[0] - start[0]) * row_t)
        g = int(start[1] + (end[1] - start[1]) * row_t)
        b = int(start[2] + (end[2] - start[2]) * row_t)
        draw.line([(0, y), (COVER_WIDTH, y)], fill=(r, g, b))
    # 叠加横向微渐变（左暗右微亮，形成斜向深度）
    horiz = Image.new("RGBA", (COVER_WIDTH, COVER_HEIGHT))
    h_draw = ImageDraw.Draw(horiz)
    for x in range(0, COVER_WIDTH, 2):
        ratio = x / max(COVER_WIDTH - 1, 1)
        alpha = int(34 * ratio)
        h_draw.rectangle([x, 0, x + 1, COVER_HEIGHT], fill=(end[0], end[1], end[2], alpha))
    return Image.alpha_composite(grad.convert("RGBA"), horiz)


def generate_cover_jpeg_bytes(
    *,
    seed_key: str,
    title: str,
    subtitle: str,
    date_label: str = "",
) -> bytes:
    idx = hashlib.sha256(seed_key.encode("utf-8")).digest()[0] % len(_PALETTES)
    palette = _PALETTES[idx]

    canvas = _build_gradient_bg(palette["bg_start"][:3], palette["bg_end"][:3])  # type: ignore[arg-type]
    overlay = Image.new("RGBA", (COVER_WIDTH, COVER_HEIGHT), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # 克制几何网格与斜线纹理
    grid_color = palette["grid"]
    for x in range(120, COVER_WIDTH, 76):
        odraw.line([(x, 0), (x, COVER_HEIGHT)], fill=grid_color, width=1)
    for y in range(60, COVER_HEIGHT, 76):
        odraw.line([(0, y), (COVER_WIDTH, y)], fill=grid_color, width=1)
    for offset in range(-200, COVER_WIDTH + 200, 140):
        odraw.line([(offset, COVER_HEIGHT), (offset + 280, 0)], fill=grid_color, width=1)

    # 右上角柔和光晕环
    glow = palette["glow"]
    odraw.ellipse([760, -140, 1180, 280], fill=glow)
    odraw.ellipse([830, -70, 1110, 210], outline=(15, 23, 42, 18), width=2)

    # 右侧 M3 极简半透明卡片轮廓
    odraw.rounded_rectangle(
        [744, 168, 1024, 318],
        radius=18,
        fill=(255, 255, 255, 110),
        outline=(15, 23, 42, 16),
        width=1,
    )
    odraw.rounded_rectangle(
        [812, 268, 1044, 408],
        radius=16,
        fill=(255, 255, 255, 110),
        outline=(15, 23, 42, 16),
        width=1,
    )

    # 左侧高亮装饰竖条（6px）
    accent = palette["accent"][:3]
    odraw.rounded_rectangle([54, 52, 60, 403], radius=3, fill=(*accent, 235))

    canvas = Image.alpha_composite(canvas, overlay)
    draw = ImageDraw.Draw(canvas)

    pill_font = _load_font(20)
    date_font = _load_font(20)
    title_font = _load_font(44)
    sub_font = _load_font(24)

    # 左上角胶囊标签 + 日期
    left_x = 92
    pill_text = "AI 分析成果"
    pill_tw = draw.textlength(pill_text, font=pill_font)
    pill_w = int(pill_tw + 48)
    pill_y = 54
    draw.rounded_rectangle(
        [left_x, pill_y, left_x + pill_w, pill_y + 40],
        radius=20,
        fill=palette["pill_bg"],
        outline=palette["pill_border"],
        width=1,
    )
    draw.ellipse([left_x + 14, pill_y + 16, left_x + 22, pill_y + 24], fill=(*accent, 255))
    draw.text((left_x + 30, pill_y + 8), pill_text, font=pill_font, fill=(31, 31, 31, 255))

    if date_label:
        draw.text((left_x + pill_w + 18, pill_y + 8), date_label, font=date_font, fill=(100, 116, 139, 255))

    # 主视觉标题（最多 2 行，精准像素折行）
    safe_title = _strip_emoji(title) or "AI 分析成果报告"
    title_lines = _wrap_text(draw, safe_title, title_font, max_width=910, max_lines=2)
    title_y = 138 if len(title_lines) == 2 else 166
    for i, line in enumerate(title_lines):
        draw.text((left_x, title_y + i * 64), line, font=title_font, fill=(24, 24, 27, 255))

    # 下方单行副文本导读
    safe_sub = _strip_emoji(subtitle)
    if safe_sub:
        sub_line = _truncate_line(draw, safe_sub, sub_font, max_width=910)
        sub_y = 326 if len(title_lines) == 2 else 284
        draw.text((left_x, sub_y), sub_line, font=sub_font, fill=(82, 88, 96, 255))

    # 底部细微标识
    foot_font = _load_font(17)
    draw.text((left_x, 388), "如皋农商银行 · One工作台", font=foot_font, fill=(120, 128, 140, 255))

    # 最外圈 1px 极细浅灰边框，避免白底聊天气泡融边
    draw.rectangle([0, 0, COVER_WIDTH - 1, COVER_HEIGHT - 1], outline=(226, 232, 240, 255), width=1)

    buf = BytesIO()
    canvas.convert("RGB").save(buf, format="JPEG", quality=85, optimize=True, progressive=True)
    return buf.getvalue()


def _cover_cache_path(short_code: str) -> Path:
    data_dir = settings.deployment_data_dir
    if data_dir is None:
        data_dir = BASE_DIR / "data"
    return Path(data_dir) / "share_covers" / f"{short_code}.jpg"


def invalidate_share_cover(short_code: str) -> None:
    if not _VALID_SHORT_CODE_RE.match(short_code or ""):
        return
    try:
        _cover_cache_path(short_code).unlink(missing_ok=True)
    except OSError:
        pass


def render_share_cover(short_code: str, db: Session) -> Optional[bytes]:
    if not _VALID_SHORT_CODE_RE.match(short_code or ""):
        return None

    row = db.query(SharedSnapshot).filter(SharedSnapshot.short_code == short_code).first()
    if not row or row.is_revoked or is_expired(row):
        return None

    cache_path = _cover_cache_path(short_code)
    if cache_path.is_file():
        return cache_path.read_bytes()

    if row.access_scope == "login":
        subtitle = "请登录 One工作台 查看完整交互图表与明细"
    else:
        raw_desc = (row.description or "").strip()
        if raw_desc:
            subtitle = raw_desc
        else:
            md_text = ""
            try:
                payload = json.loads(row.payload_json)
                if isinstance(payload, dict):
                    md_text = str(payload.get("markdown") or "")
            except Exception:
                md_text = ""
            subtitle = strip_markdown_summary(md_text, 120) or "点击查看交互式数据分析结论与高清图表"

    created = row.created_at if isinstance(row.created_at, datetime) else datetime.utcnow()
    jpeg_bytes = generate_cover_jpeg_bytes(
        seed_key=short_code,
        title=row.title or "AI 分析成果",
        subtitle=subtitle,
        date_label=created.strftime("%Y-%m-%d"),
    )

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_name(f".{short_code}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    tmp_path.write_bytes(jpeg_bytes)
    os.replace(tmp_path, cache_path)
    return jpeg_bytes
