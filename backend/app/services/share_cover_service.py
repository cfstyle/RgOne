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

from PIL import Image, ImageDraw, ImageFont, ImageOps
from sqlalchemy.orm import Session

from backend.app.core.config import BASE_DIR, settings
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.services.share_meta_service import strip_markdown_summary
from backend.app.services.share_service import is_expired

COVER_WIDTH = 1068
COVER_HEIGHT = 455
_COVER_CACHE_VERSION = "v2"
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

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
_FONT_PATH = _ASSETS_DIR / "fonts" / "NotoSansSC-Bold.ttf"
_TEMPLATES_DIR = _ASSETS_DIR / "cover_templates"

_THEMES: Tuple[Dict[str, object], ...] = (
    # 0. 曜石白 · 趋势报表（经典 Studio Minimal）
    {
        "key": "obsidian",
        "template": "template_0_obsidian.jpg",
        "bg_start": (250, 250, 251),
        "bg_end": (236, 239, 243),
        "icon_bg": (24, 24, 27),
        "tag_color": (51, 65, 85),
        "keywords": ("复盘", "统计", "报表", "挖掘", "趋势", "对比", "看板", "监控", "主题域", "sql"),
    },
    # 1. 碧玉青 · 风控穿透（祖母绿）
    {
        "key": "emerald",
        "template": "template_1_emerald.jpg",
        "bg_start": (242, 251, 247),
        "bg_end": (211, 242, 229),
        "icon_bg": (5, 122, 85),
        "tag_color": (15, 118, 110),
        "keywords": ("风险", "风控", "排查", "穿透", "押品", "担保", "不良", "预警", "合规", "核查", "授信", "贷前", "贷后", "审计"),
    },
    # 2. 琥珀金 · 商务简报（暖金橙）
    {
        "key": "amber",
        "template": "template_2_amber.jpg",
        "bg_start": (255, 253, 247),
        "bg_end": (248, 232, 200),
        "icon_bg": (180, 83, 9),
        "tag_color": (146, 64, 14),
        "keywords": ("简报", "汇报", "总结", "方案", "纪要", "指南", "清单", "摘要", "手册", "公告", "制度", "流程", "规范"),
    },
    # 3. 金融蓝 · 经营洞察（钴蓝）
    {
        "key": "blue",
        "template": "template_3_blue.jpg",
        "bg_start": (242, 247, 255),
        "bg_end": (214, 230, 255),
        "icon_bg": (29, 78, 216),
        "tag_color": (37, 99, 235),
        "keywords": ("存款", "贷款", "存贷", "客户", "资金", "余额", "收益", "利率", "指标", "经营", "理财", "零售", "对公", "资产"),
    },
)

# 场景关键词匹配顺序：优先业务强语义（风控 -> 简报 -> 经营 -> 趋势），未命中则哈希轮换
_KEYWORD_MATCH_ORDER = (1, 2, 3, 0)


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
    return grad.convert("RGBA")


def _select_theme(seed_key: str, title: str, subtitle: str) -> Dict[str, object]:
    probe = f"{title or ''} {subtitle or ''}".lower()
    for idx in _KEYWORD_MATCH_ORDER:
        theme = _THEMES[idx]
        keywords = theme["keywords"]
        if isinstance(keywords, tuple) and any(kw in probe for kw in keywords):
            return theme
    hash_idx = hashlib.sha256((seed_key or "").encode("utf-8")).digest()[0] % len(_THEMES)
    return _THEMES[hash_idx]


def _load_template_canvas(theme: Dict[str, object]) -> Image.Image:
    template_name = str(theme.get("template") or "")
    template_path = _TEMPLATES_DIR / template_name
    if template_name and template_path.is_file():
        with Image.open(template_path) as img:
            rgb = img.convert("RGB")
            if rgb.size != (COVER_WIDTH, COVER_HEIGHT):
                rgb = ImageOps.fit(rgb, (COVER_WIDTH, COVER_HEIGHT), method=Image.Resampling.LANCZOS)
            return rgb.convert("RGBA")
    # 兜底渐变背景（模板文件缺失时仍保证正常出图）
    bg_start = theme["bg_start"]
    bg_end = theme["bg_end"]
    return _build_gradient_bg(bg_start, bg_end)  # type: ignore[arg-type]


def generate_cover_jpeg_bytes(
    *,
    seed_key: str,
    title: str,
    subtitle: str,
    date_label: str = "",
) -> bytes:
    theme = _select_theme(seed_key, title, subtitle)
    canvas = _load_template_canvas(theme)
    draw = ImageDraw.Draw(canvas)

    icon_bg: Tuple[int, int, int] = theme["icon_bg"]  # type: ignore[assignment]
    tag_color: Tuple[int, int, int] = theme["tag_color"]  # type: ignore[assignment]

    # 左侧 54% 安全排版区（右侧留给预制 Studio Minimal 悬浮数据白卡）
    left_x = 58
    text_max_w = 505

    # 左上角主题色圆角品牌标 ("1✦") + 轻标识
    icon_size = 34
    icon_y = 54
    draw.rounded_rectangle(
        [left_x, icon_y, left_x + icon_size, icon_y + icon_size],
        radius=9,
        fill=(*icon_bg, 255),
    )
    icon_font = _load_font(20)
    draw.text((left_x + 10, icon_y + 4), "1", font=icon_font, fill=(255, 255, 255, 255))
    draw.ellipse([left_x + 23, icon_y + 7, left_x + 28, icon_y + 12], fill=(255, 255, 255, 235))

    brand_font = _load_font(18)
    draw.text((left_x + icon_size + 12, icon_y + 5), "One工作台 · AI 分析", font=brand_font, fill=(*tag_color, 255))

    # 主视觉标题（最多 2 行，精准像素折行）
    title_font = _load_font(36)
    safe_title = _strip_emoji(title) or "AI 分析成果报告"
    title_lines = _wrap_text(draw, safe_title, title_font, max_width=text_max_w, max_lines=2)
    title_y = 132 if len(title_lines) == 2 else 156
    for i, line in enumerate(title_lines):
        draw.text((left_x, title_y + i * 54), line, font=title_font, fill=(17, 24, 39, 255))

    # 副文本导读（最多 2 行，克制次级灰）
    sub_font = _load_font(20)
    safe_sub = _strip_emoji(subtitle)
    if safe_sub:
        sub_lines = _wrap_text(draw, safe_sub, sub_font, max_width=text_max_w, max_lines=2)
        sub_y = 264 if len(title_lines) == 2 else 232
        for i, line in enumerate(sub_lines):
            draw.text((left_x, sub_y + i * 32), line, font=sub_font, fill=(71, 85, 105, 255))

    # 底部机构与日期
    foot_font = _load_font(16)
    footer_text = f"如皋农商银行  ·  {date_label}" if date_label else "如皋农商银行 · One工作台"
    draw.text((left_x, 384), footer_text, font=foot_font, fill=(100, 116, 139, 255))

    # 最外圈 1px 极细浅灰边框，避免白底聊天气泡融边
    draw.rectangle([0, 0, COVER_WIDTH - 1, COVER_HEIGHT - 1], outline=(226, 232, 240, 255), width=1)

    buf = BytesIO()
    canvas.convert("RGB").save(buf, format="JPEG", quality=86, optimize=True, progressive=True)
    return buf.getvalue()


def _cover_cache_path(short_code: str) -> Path:
    data_dir = settings.deployment_data_dir
    if data_dir is None:
        data_dir = BASE_DIR / "data"
    return Path(data_dir) / "share_covers" / f"{short_code}.{_COVER_CACHE_VERSION}.jpg"


def invalidate_share_cover(short_code: str) -> None:
    if not _VALID_SHORT_CODE_RE.match(short_code or ""):
        return
    data_dir = settings.deployment_data_dir or (BASE_DIR / "data")
    covers_dir = Path(data_dir) / "share_covers"
    for filename in (f"{short_code}.jpg", f"{short_code}.{_COVER_CACHE_VERSION}.jpg"):
        try:
            (covers_dir / filename).unlink(missing_ok=True)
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
