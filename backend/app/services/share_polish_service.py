from __future__ import annotations

import json
import re
from typing import Any, Dict, List

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.security import decrypt_secret
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.models.token import UserToken
from backend.app.schemas.share import SharePolishRequest

_MAX_POLISH_BYTES = 100 * 1024

_SYSTEM_PROMPT = (
    "你是资深企业数据分析报告编辑。请将用户提供的 AI 对话分析原文整理成结构清晰、适合领导和同事直接阅读的专业简报。\n"
    "必须严格遵守：\n"
    "1. 严禁编造、删改或重新计算任何数字、金额、百分比、日期、指标名称与业务事实；\n"
    "2. 剔除对话客套话与过程性废话，将冗长无分段的文字拆分为结构清晰的 Markdown（核心结论摘要 + 分级标题 + 简洁要点/表格 + 关键数据加粗）；\n"
    "3. 根据每个图表的标题语义，将对应的 [[RGONE_CHART:xxx]] 独占一行穿插编排到最匹配的章节正文下方（即使原文未写占位符也要按语义插入）；严禁改名、遗漏或全部堆在文末；\n"
    "4. 同时给出精炼的 title（<=40字）与 1~2 句核心导读 description（<=160字）。\n"
    "只输出严格 JSON 对象，不要附加任何解释或 Markdown 代码块包裹："
    '{"title":"...","description":"...","markdown":"..."}'
)


def _load_gateway_and_key(employee: Employee, db: Session) -> tuple[str, str, str]:
    tok = db.query(UserToken).filter(UserToken.emp_no == employee.emp_no).first()
    if not tok or tok.status != "active" or not tok.api_key_encrypted:
        raise HTTPException(status_code=400, detail="请先申领专属 API Key 后再使用 AI 智能排版")
    try:
        api_key = decrypt_secret(tok.api_key_encrypted).strip()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="个人 API Key 解密失败，请先重置或重新申领") from exc
    if not api_key:
        raise HTTPException(status_code=400, detail="请先申领专属 API Key 后再使用 AI 智能排版")
    s_url = db.query(SystemSetting).filter(SystemSetting.key == "new_api_base_url").first()
    base_url = (s_url.value if s_url and s_url.value else settings.NEW_API_BASE_URL).strip().rstrip("/")
    if not base_url.endswith("/v1"):
        base_url = f"{base_url}/v1"
    s_model = db.query(SystemSetting).filter(SystemSetting.key == "default_agent_model").first()
    model = (s_model.value if s_model and s_model.value else settings.DEFAULT_AGENT_MODEL).strip()
    return f"{base_url}/chat/completions", model, api_key


def _parse_polish_json(raw_text: str) -> Dict[str, Any]:
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", raw_text or "", flags=re.IGNORECASE).strip()
    fence = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    m = re.search(r"\{[\s\S]*\}", cleaned)
    candidates = [cleaned] + ([m.group(0)] if m else [])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    raise HTTPException(status_code=502, detail="AI 返回格式异常，请重试")


def _ensure_chart_placeholders(markdown: str, chart_ids: List[str]) -> str:
    result = markdown.strip()
    missing = [f"[[RGONE_CHART:{cid}]]" for cid in chart_ids if cid and f"[[RGONE_CHART:{cid}]]" not in result]
    if missing:
        result = f"{result}\n\n" + "\n\n".join(missing)
    return result.strip()


def _merge_chart_refs(body: SharePolishRequest) -> tuple[List[str], List[str]]:
    merged_ids: List[str] = []
    title_by_id: Dict[str, str] = {}
    for ref in body.charts or []:
        cid = (ref.id or "").strip()
        if not cid:
            continue
        if cid not in title_by_id:
            merged_ids.append(cid)
            title_by_id[cid] = (ref.title or "").strip()
    for raw_id in body.chart_ids or []:
        cid = (raw_id or "").strip()
        if not cid:
            continue
        if cid not in title_by_id:
            merged_ids.append(cid)
            title_by_id[cid] = ""
    lines = [
        f"- [[RGONE_CHART:{cid}]]：{title_by_id[cid] or '交互式图表'}"
        for cid in merged_ids
    ]
    return merged_ids, lines


async def polish_share_draft(body: SharePolishRequest, employee: Employee, db: Session) -> Dict[str, str]:
    if len(body.markdown.encode("utf-8")) > _MAX_POLISH_BYTES:
        raise HTTPException(status_code=413, detail="待排版正文超过 100KB 上限")
    endpoint, model, api_key = _load_gateway_and_key(employee, db)
    merged_ids, chart_lines = _merge_chart_refs(body)
    charts_block = "\n".join(chart_lines) if chart_lines else "（无）"
    user_prompt = (
        f"当前标题：{body.title or '（待拟定）'}\n原始提问：{body.question or '（无）'}\n"
        f"需穿插编排的图表清单：\n{charts_block}\n\n分析原文：\n{body.markdown}"
    )
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", "content": user_prompt}],
    }
    try:
        async with httpx.AsyncClient(timeout=45.0, trust_env=False) as client:
            resp = await client.post(endpoint, headers={"Authorization": f"Bearer {api_key}"}, json=payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="AI 排版总结超时，请稍后重试") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接大模型网关失败: {exc}") from exc
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"大模型网关返回异常 ({resp.status_code})")
    try:
        content = resp.json()["choices"][0]["message"]["content"]
    except Exception as exc:
        raise HTTPException(status_code=502, detail="大模型网关响应结构异常") from exc
    parsed = _parse_polish_json(content)
    return {
        "title": str(parsed.get("title") or body.title or "AI 分析成果").strip()[:40],
        "description": str(parsed.get("description") or "").strip()[:160],
        "markdown": _ensure_chart_placeholders(str(parsed.get("markdown") or body.markdown), merged_ids),
    }
