#!/usr/bin/env python3
"""批量翻译 LibreChat 缺失的 zh-Hans i18n 键（零三方依赖，仅用 Python 3 标准库）。

用法:
  OPENAI_BASE_URL=https://your-llm-gateway/v1 \
  OPENAI_API_KEY=sk-xxx \
  OPENAI_MODEL=Qwen3.7-Plus-VL-Thinking-INT8 \
  python3 translate-missing-zh.py

特性:
  - 60 条/批、4 路并发，2685 条约 1 分钟完成
  - 自动断点续传（每完成一批立即落盘 zh-Hans-overrides.json）
  - 强制校验 {{placeholder}} 占位符 1:1 完整保留
  - 自动将英文界面里的 LibreChat 品牌词统一为 OneChat
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

PLACEHOLDER_RE = re.compile(r"\{\{[^}]+\}\}")

SYSTEM_PROMPT = """你是资深银行级 AI 应用前端本地化专家，负责将 OneChat（基于 LibreChat）的英文 UI 文案翻译为自然、简洁、专业的简体中文。

严格规则：
1. 输入是一个 JSON 对象（key -> 英文原文），必须严格返回一个合法 JSON 对象，key 与输入完全一致，不得增删或改名，不要输出任何 markdown 代码块标记或解释文字。
2. 严禁修改、删除或翻译任何双花括号占位符（如 {{count}}、{{name}}、{{0}}、{{tool}}），必须原样保留。
3. 文案中的 "LibreChat" 统一译为 "OneChat"；"Agent" 译为 "智能体"；"Project / Projects" 译为 "项目"；"Context / Context window" 译为 "上下文 / 上下文窗口"；"Compact context" 译为 "压缩上下文"；"Skills" 保留 "Skills" 或译为 "技能"（与侧边栏保持简洁一致）；"MCP"、"API"、"Token"、"JSON"、"PDF"、"Excel" 等通用技术缩写保留英文。
4. 按钮、菜单标签和短提示尽量简短地道，避免机翻腔。"""


def extract_placeholders(text: str) -> List[str]:
    return sorted(PLACEHOLDER_RE.findall(text))


def call_llm(
    base_url: str,
    api_key: str,
    model: str,
    batch: Dict[str, str],
    timeout: int = 120,
) -> Dict[str, str]:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "请将以下 JSON 对象中的英文 value 翻译为简体中文，仅输出 JSON：\n"
                + json.dumps(batch, ensure_ascii=False),
            },
        ],
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    content = (data["choices"][0]["message"].get("content") or "").strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError("LLM 返回内容不是 JSON 对象")
    return {str(k): str(v) for k, v in parsed.items()}


def translate_batch(
    idx: int,
    total_batches: int,
    batch: Dict[str, str],
    base_url: str,
    api_key: str,
    model: str,
) -> Tuple[int, Dict[str, str], List[str]]:
    last_err = None
    for attempt in range(1, 4):
        try:
            translated = call_llm(base_url, api_key, model, batch)
            valid: Dict[str, str] = {}
            bad_keys: List[str] = []
            for k, src in batch.items():
                val = translated.get(k)
                if not isinstance(val, str) or not val.strip():
                    bad_keys.append(k)
                    continue
                if extract_placeholders(src) != extract_placeholders(val):
                    bad_keys.append(k)
                    continue
                valid[k] = val
            return idx, valid, bad_keys
        except Exception as exc:
            last_err = exc
            time.sleep(2 * attempt)
    raise RuntimeError(f"批次 {idx}/{total_batches} 连续 3 次失败: {last_err}")


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    default_input = script_dir / "missing_zh.json"
    if not default_input.is_file():
        alt = script_dir.parent / "pathches" / "missing_zh.json"
        if alt.is_file():
            default_input = alt

    parser = argparse.ArgumentParser(description="批量翻译 LibreChat 缺失中文键")
    parser.add_argument("--input", type=Path, default=default_input)
    parser.add_argument("--output", type=Path, default=script_dir / "zh-Hans-overrides.json")
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", ""))
    parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY", ""))
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL", "Qwen3.7-Plus-VL-Thinking-INT8"))
    parser.add_argument("--batch-size", type=int, default=60)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    if not args.input.is_file():
        print(f"找不到输入文件: {args.input}", file=sys.stderr)
        sys.exit(1)
    if not args.base_url or not args.api_key:
        print("请设置环境变量 OPENAI_BASE_URL 与 OPENAI_API_KEY（或通过 --base-url / --api-key 传入）", file=sys.stderr)
        sys.exit(1)

    missing: Dict[str, str] = json.loads(args.input.read_text(encoding="utf-8"))
    existing: Dict[str, str] = {}
    if args.output.is_file():
        existing = json.loads(args.output.read_text(encoding="utf-8"))
        print(f"检测到已有进度: {len(existing)} 条，将跳过已完成条目继续翻译。")

    todo_items = [(k, v) for k, v in missing.items() if k not in existing]
    if not todo_items:
        print(f"全部 {len(missing)} 条已翻译完成，输出文件: {args.output}")
        return

    batches = [
        dict(todo_items[i : i + args.batch_size])
        for i in range(0, len(todo_items), args.batch_size)
    ]
    print(f"待翻译 {len(todo_items)} 条，共 {len(batches)} 批（{args.workers} 路并发，模型 {args.model}）...")

    lock = threading.Lock()
    all_bad: List[str] = []
    done_batches = 0

    def save_checkpoint() -> None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.output.with_suffix(".json.tmp")
        ordered = {k: existing[k] for k in missing if k in existing}
        tmp.write_text(json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(args.output)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [
            pool.submit(translate_batch, i + 1, len(batches), b, args.base_url, args.api_key, args.model)
            for i, b in enumerate(batches)
        ]
        for fut in concurrent.futures.as_completed(futs):
            b_idx, valid, bad = fut.result()
            with lock:
                existing.update(valid)
                all_bad.extend(bad)
                done_batches += 1
                save_checkpoint()
                print(
                    f"  [{done_batches}/{len(batches)}] 批次 #{b_idx} 完成: "
                    f"+{len(valid)} 条 (异常 {len(bad)} 条, 累计 {len(existing)}/{len(missing)})"
                )

    print(f"\n完成！已写入 {args.output}（共 {len(existing)}/{len(missing)} 条）")
    if all_bad:
        print(f"有 {len(all_bad)} 条因占位符校验未通过被跳过，可再次运行本脚本自动重试: {all_bad[:10]}")


if __name__ == "__main__":
    main()
