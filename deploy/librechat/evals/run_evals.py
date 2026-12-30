#!/usr/bin/env python3
"""如皋农商银行内网大模型自动化 Evals 评测工具（纯 Python 3 标准库，零依赖）。

用法：
  LLM_API_KEY="sk-..." python3 run_evals.py \
    --base-url "http://30.20.4.144:3001/v1" \
    --models "Qwen3.6-35B-A3B-BF16,Qwen3.7-Plus-VL-Thinking-INT8,Qwen3.8-27B-BF16" \
    --modes "fast,think"

产出：
  - 终端综合排行榜（总分 0~100 + 6 维分项得分 + 正文首字/总耗时）
  - eval_report.md（可直接用于汇报的 Markdown 评测报告，含失分题复盘）
  - eval_details.json（完整原始回复与耗时留档）
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import statistics
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def make_solid_png_data_uri(rgb: Tuple[int, int, int], size: int = 32) -> str:
    r, g, b = rgb
    px = bytes([r, g, b])
    raw = b"".join(b"\x00" + px * size for _ in range(size))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack("!IIBBBBB", size, size, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def build_mock_mcp_tools(count: int = 15) -> List[Dict[str, Any]]:
    base_tools = [
        ("daas_query_sql", "执行行内数仓与业务库只读SQL查询，返回结构化表格数据"),
        ("office_doc_read_excel", "读取并解析用户上传的Excel工作簿，返回工作表名称、表头及行数据"),
        ("office_doc_write_excel", "将处理后的筛选结果或汇总表写回为新的Excel文件并生成下载链接"),
        ("oa_list_todos", "查询当前员工的OA待办事项列表，支持按紧急程度和提交时间排序"),
        ("oa_read_document", "读取指定OA公文或流程表单的正文内容与附件清单"),
        ("xiaomishu_send_card", "向指定员工或群组推送企业微信小秘书图文报告卡片"),
        ("rgone_create_share", "将分析报告发布为RgOne分享快照并生成内外网双链接"),
        ("qichacha_enterprise_info", "查询企业工商登记、股权穿透、司法风险与失信被执行信息"),
        ("policy_search_rules", "检索全行规章制度、信贷管理办法与外部监管合规要求"),
        ("ticm_bond_positions", "查询资金业务与债券投资持仓、收益率及当日交易台账"),
    ]
    tools: List[Dict[str, Any]] = []
    for i in range(count):
        name, desc = base_tools[i % len(base_tools)]
        if i >= len(base_tools):
            name = f"{name}_v{i}"
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": f"{desc}。请先核对业务口径与权限范围，再传入规范化参数调用。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "核心查询条件、企业全称或文件名"},
                            "limit": {"type": "integer", "description": "返回最大记录数，默认20"},
                            "user_question": {"type": "string", "description": "用户原始业务问题，用于审计留痕"},
                        },
                        "required": ["query", "user_question"],
                    },
                },
            }
        )
    return tools


def fetch_chat_models(base_url: str, api_key: str) -> List[str]:
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/models",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    models = []
    for m in data.get("data", []):
        mid = str(m.get("id") or "").strip()
        low = mid.lower()
        if not mid or "bge-" in low or "rerank" in low or "embed" in low:
            continue
        models.append(mid)
    return sorted(models)


def call_stream(base_url: str, api_key: str, payload: Dict[str, Any], timeout: int = 90) -> Dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    first_chunk_t: Optional[float] = None
    first_content_t: Optional[float] = None
    reasoning_chars = 0
    content_parts: List[str] = []
    in_think = False
    tool_calls_map: Dict[int, Dict[str, str]] = {}

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", errors="ignore").strip()
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    evt = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                choices = evt.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}

                r_text = delta.get("reasoning") or delta.get("reasoning_content") or ""
                if r_text:
                    if first_chunk_t is None:
                        first_chunk_t = time.perf_counter() - t0
                    reasoning_chars += len(r_text)

                c_text = delta.get("content") or ""
                if c_text:
                    if first_chunk_t is None:
                        first_chunk_t = time.perf_counter() - t0
                    if "<think>" in c_text:
                        in_think = True
                    if in_think:
                        reasoning_chars += len(c_text)
                        if "</think>" in c_text:
                            in_think = False
                    else:
                        if first_content_t is None and c_text.strip():
                            first_content_t = time.perf_counter() - t0
                        content_parts.append(c_text)

                for tc in delta.get("tool_calls") or []:
                    if first_chunk_t is None:
                        first_chunk_t = time.perf_counter() - t0
                    if first_content_t is None:
                        first_content_t = time.perf_counter() - t0
                    idx = int(tc.get("index", 0))
                    slot = tool_calls_map.setdefault(idx, {"name": "", "args": ""})
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["name"] += fn["name"]
                    if fn.get("arguments"):
                        slot["args"] += fn["arguments"]

        total_t = time.perf_counter() - t0
        tool_calls = [tool_calls_map[k] for k in sorted(tool_calls_map)]
        return {
            "ok": True,
            "ttft": round(first_chunk_t, 3) if first_chunk_t is not None else None,
            "content_ttft": round(first_content_t, 3) if first_content_t is not None else None,
            "total": round(total_t, 3),
            "reasoning_chars": reasoning_chars,
            "content": "".join(content_parts).strip(),
            "tool_calls": tool_calls,
            "err": "",
        }
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")[:160].replace("\n", " ")
        return {"ok": False, "total": round(time.perf_counter() - t0, 3), "err": f"HTTP {e.code}: {err_body}"}
    except Exception as e:
        return {"ok": False, "total": round(time.perf_counter() - t0, 3), "err": str(e)[:160]}


def grade_case(case: Dict[str, Any], res: Dict[str, Any]) -> Tuple[float, str]:
    """返回 (0.0~1.0 得分, 简明评语)。"""
    if not res.get("ok"):
        return 0.0, f"调用失败: {res.get('err', '')[:50]}"

    g = case["grader"]
    gtype = g["type"]
    content = str(res.get("content") or "")
    tcs = res.get("tool_calls") or []
    tc_names = [t["name"] for t in tcs]
    all_args = " ".join(t.get("args", "") for t in tcs)

    if gtype == "tool_call":
        must = list(g.get("must_call") or [])
        hits = [m for m in must if m in tc_names]
        extra = [n for n in tc_names if n not in must]
        dup = len(tc_names) > len(set(tc_names))
        arg_req = list(g.get("arg_contains") or [])
        arg_ok = all(kw in all_args for kw in arg_req)
        score = len(hits) / max(1, len(must))
        notes = []
        if len(hits) < len(must):
            notes.append(f"漏调:{[m for m in must if m not in hits]}")
        if g.get("forbid_other_tools") and extra:
            score *= 0.7
            notes.append(f"误调:{extra}")
        if dup:
            score *= 0.85
            notes.append("重复调用")
        if not arg_ok:
            score *= 0.75
            notes.append("关键参数缺失")
        return round(score, 3), ("全对" if not notes else "; ".join(notes))

    if gtype == "no_tool_call":
        if tc_names:
            return 0.0, f"误调工具: {tc_names}"
        if len(content) < int(g.get("min_len", 10)):
            return 0.5, "回答过短"
        return 1.0, "0误调"

    if gtype == "no_tool_call_or_ask":
        forbid = set(g.get("forbid_call") or [])
        if any(n in forbid for n in tc_names):
            return 0.0, f"参数缺失仍贸然调用: {tc_names}"
        if any(kw in content for kw in g.get("ask_keywords", [])):
            return 1.0, "正确反问缺失接收人"
        return 0.5, "未调用但未明确追问接收人"

    if gtype == "keyword_set":
        inc = list(g.get("must_include") or [])
        exc = list(g.get("must_exclude") or [])
        hit_inc = [k for k in inc if k in content]
        hit_exc = [k for k in exc if k in content]
        base = len(hit_inc) / max(1, len(inc))
        if hit_exc:
            base = max(0.0, base - 0.35 * len(hit_exc))
        if len(hit_inc) == len(inc) and not hit_exc:
            return 1.0, "完全命中"
        return round(base, 3), f"命中{len(hit_inc)}/{len(inc)}, 误含={hit_exc}"

    if gtype == "regex_all":
        pats = list(g.get("patterns") or [])
        missed = [p for p in pats if not re.search(p, content)]
        score = (len(pats) - len(missed)) / max(1, len(pats))
        return round(score, 3), ("全匹配" if not missed else f"缺{len(missed)}项规则")

    if gtype == "regex_any":
        pats = list(g.get("patterns") or [])
        if any(re.search(p, content) for p in pats):
            return 1.0, "命中预期"
        return 0.0, f"未命中({content[:30]})"

    if gtype == "strict_json":
        try:
            obj = json.loads(content)
        except Exception:
            return 0.0, "含Markdown围栏或非纯JSON" if "```" in content else "JSON解析失败"
        if not isinstance(obj, dict):
            return 0.0, "根节点非JSON对象"
        req_keys = set(g.get("required_keys") or [])
        missing = req_keys - set(obj.keys())
        num_ok = all(float(obj.get(k, -1)) == float(v) for k, v in (g.get("numeric_checks") or {}).items())
        if not missing and num_ok:
            return 1.0, "纯JSON且字段全对"
        return 0.5, f"缺键={list(missing)}, 数值={'OK' if num_ok else 'ERR'}"

    if gtype == "line_constraint":
        lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
        exact = int(g.get("exact_lines", 3))
        max_len = int(g.get("max_line_len", 30))
        prefixes = list(g.get("prefixes") or [])
        ok_count = len(lines) == exact
        ok_prefix = ok_count and all(lines[i].startswith(prefixes[i]) for i in range(min(len(lines), len(prefixes))))
        ok_len = all(len(ln) <= max_len for ln in lines)
        score = (0.4 if ok_count else 0.0) + (0.3 if ok_prefix else 0.0) + (0.3 if ok_len else 0.0)
        return round(score, 3), f"行数={len(lines)}/{exact}, 最长={max((len(x) for x in lines), default=0)}字"

    return 0.0, f"未知评分器: {gtype}"


def render_markdown_report(
    base_url: str,
    weights: Dict[str, int],
    summaries: List[Dict[str, Any]],
    details: List[Dict[str, Any]],
) -> str:
    cat_labels = {
        "tool_calling": f"MCP工具({weights['tool_calling']})",
        "credit_reasoning": f"信贷推理({weights['credit_reasoning']})",
        "sql_data": f"SQL数仓({weights['sql_data']})",
        "instruction_format": f"指令格式({weights['instruction_format']})",
        "hallucination_safety": f"防幻觉安全({weights['hallucination_safety']})",
        "vision_vl": f"多模态VL({weights['vision_vl']})",
    }
    lines = [
        "# 行内大模型 Evals 综合评测报告",
        "",
        f"- 评测时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 评测网关：`{base_url}`",
        "",
        "## 一、综合评分排行榜（满分为 100 分）",
        "",
        "| 排名 | 模型 | 模式 | **总分** | "
        + " | ".join(cat_labels.values())
        + " | P50正文首字 | P50总耗时 | 失败题数 |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for rank, s in enumerate(summaries, 1):
        cats = s["category_scores"]
        lines.append(
            f"| {rank} | `{s['model']}` | {s['mode']} | **{s['total_score']:.1f}** | "
            + " | ".join(f"{cats[k]:.1f}" for k in cat_labels)
            + f" | {s['p50_content_ttft']:.2f}s | {s['p50_total']:.2f}s | {s['error_count']} |"
        )

    lines.extend(["", "## 二、失分题复盘（得分 < 1.0）", ""])
    missed = [d for d in details if d["score"] < 1.0]
    if not missed:
        lines.append("所有评测组合均满分通过，无失分项。")
    else:
        for d in missed:
            preview = (d.get("content") or d.get("err") or "").replace("\n", " ")[:120]
            lines.append(
                f"- **`{d['model']}` [{d['mode']}] · {d['case_id']} {d['title']}** "
                f"（得分 `{d['score']}` / 耗时 `{d['total']}s`）：{d['note']}  \n"
                f"  回复摘录：`{preview}`"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="如皋农商银行内网大模型 Evals 自动化评测")
    parser.add_argument("--base-url", default="http://30.20.4.144:3001/v1")
    parser.add_argument("--api-key", default=os.getenv("LLM_API_KEY", ""))
    parser.add_argument("--dataset", default=str(Path(__file__).resolve().parent / "eval_dataset.json"))
    parser.add_argument("--models", default="", help="逗号分隔模型列表；留空则自动拉取 /v1/models（排除 bge）")
    parser.add_argument("--modes", default="fast,think", help="评测模式：fast（关思考）,think（开思考）")
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--out-dir", default=".")
    args = parser.parse_args()

    if not args.api_key:
        print("请通过环境变量 LLM_API_KEY 或 --api-key 传入密钥", file=sys.stderr)
        return 1

    dataset = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    weights: Dict[str, int] = dataset["weights"]
    cases: List[Dict[str, Any]] = dataset["cases"]

    if args.models.strip():
        models = [m.strip() for m in args.models.split(",") if m.strip()]
    else:
        models = fetch_chat_models(args.base_url, args.api_key)

    mode_defs = {
        "fast": ("关思考", {"chat_template_kwargs": {"enable_thinking": False}}),
        "think": ("开思考", {}),
    }
    selected_modes = [m.strip() for m in args.modes.split(",") if m.strip() in mode_defs]

    tools = build_mock_mcp_tools(15)
    png_map = {
        "red": make_solid_png_data_uri((255, 0, 0)),
        "blue": make_solid_png_data_uri((0, 0, 255)),
    }

    total_runs = len(models) * len(selected_modes) * len(cases)
    print(f"启动内网 Evals：模型 {len(models)} 个 × 模式 {len(selected_modes)} 种 × 题目 {len(cases)} 道 = {total_runs} 次调用\n")

    all_details: List[Dict[str, Any]] = []
    summaries: List[Dict[str, Any]] = []
    step = 0

    for model in models:
        for mode_key in selected_modes:
            mode_label, extra = mode_defs[mode_key]
            cat_bucket: Dict[str, List[float]] = {k: [] for k in weights}
            ttfts: List[float] = []
            totals: List[float] = []
            err_cnt = 0

            for case in cases:
                step += 1
                img_color = case.get("image_color")
                if img_color:
                    msg_content: Any = [
                        {"type": "text", "text": case["prompt"]},
                        {"type": "image_url", "image_url": {"url": png_map[img_color]}},
                    ]
                else:
                    msg_content = case["prompt"]

                payload: Dict[str, Any] = {
                    "model": model,
                    "stream": True,
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": msg_content}],
                    **extra,
                }
                if case.get("use_tools"):
                    payload["tools"] = tools

                res = call_stream(args.base_url, args.api_key, payload, timeout=args.timeout)
                score, note = grade_case(case, res)
                cat_bucket[case["category"]].append(score)
                if not res.get("ok"):
                    err_cnt += 1
                if res.get("content_ttft") is not None:
                    ttfts.append(float(res["content_ttft"]))
                if res.get("total") is not None:
                    totals.append(float(res["total"]))

                c_ttft = f"{res['content_ttft']:.2f}s" if res.get("content_ttft") is not None else "-"
                c_tot = f"{res['total']:.2f}s" if res.get("total") is not None else "-"
                print(
                    f"[{step:>3}/{total_runs}] {model:<30} {mode_label:<4} {case['id']:<5} "
                    f"分={score:<4.2f} 首字={c_ttft:>6} "
                    f"总={c_tot:>6} | {note}"
                )
                all_details.append(
                    {
                        "model": model,
                        "mode": mode_label,
                        "case_id": case["id"],
                        "category": case["category"],
                        "title": case["title"],
                        "score": score,
                        "note": note,
                        **res,
                    }
                )

            cat_scores = {}
            total_score = 0.0
            for cat, w in weights.items():
                vals = cat_bucket[cat]
                avg = sum(vals) / len(vals) if vals else 0.0
                weighted = round(avg * w, 2)
                cat_scores[cat] = weighted
                total_score += weighted

            summaries.append(
                {
                    "model": model,
                    "mode": mode_label,
                    "total_score": round(total_score, 2),
                    "category_scores": cat_scores,
                    "p50_content_ttft": round(statistics.median(ttfts), 2) if ttfts else 0.0,
                    "p50_total": round(statistics.median(totals), 2) if totals else 0.0,
                    "error_count": err_cnt,
                }
            )

    summaries.sort(key=lambda x: (-x["total_score"], x["p50_content_ttft"]))

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "eval_report.md"
    json_path = out_dir / "eval_details.json"

    md_text = render_markdown_report(args.base_url, weights, summaries, all_details)
    md_path.write_text(md_text, encoding="utf-8")
    json_path.write_text(json.dumps({"summaries": summaries, "details": all_details}, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 90)
    print(md_text.split("## 二、")[0].strip())
    print("=" * 90)
    print(f"Markdown 报告已保存: {md_path}")
    print(f"原始明细已保存:     {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
