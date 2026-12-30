#!/usr/bin/env python3
"""OneChat（LibreChat）模型收敛安全迁移脚本（双通道：快速=关思考 / 思考=开思考）。

目标：
- 收敛为 2 个对齐省行「鼎鼎」心智的场景化入口，隐藏底层模型名与二级菜单（enforce: true）：
  - fast-mode  -> 快速（default: true，关思考 chat_template_kwargs.enable_thinking=false，默认 Qwen3.6-35B-A3B-BF16）
  - think-mode -> 思考（default: false，开思考，默认 Qwen3.8-27B-BF16）
- 强制候选唯一性校验：未显式传入 --fast-model / --think-model 时，若原配置中匹配 0 个或 >1 个候选立即报错退出。
- 默认 --dry-run 预览变更；仅在显式传入 --apply 时先备份时间戳 .bak 再写盘。
- 尽量保留关键内网避坑注释（优先 ruamel.yaml；回退 PyYAML 时自动补注关键说明）。
"""

from __future__ import annotations

import argparse
import copy
import difflib
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from ruamel.yaml import YAML as RuamelYAML  # type: ignore
except ImportError:
    RuamelYAML = None  # type: ignore

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None  # type: ignore

HEADER_COMMENT = """# OneChat（LibreChat）生产配置（已通过 converge-models.py 收敛为快速/思考双通道）
# 关键内网避坑约束：
# 1. endpoints.custom[].apiKey 为必填占位，实际鉴权由 rgone-nginx-1:8089 按 OIDC Token 换为个人 sk-...
# 2. mcpServers.ach.url 必须使用字面量完整路径且保留末尾斜杠 /mcp/（防 307 重定向被 SSRF 拦截）
# 3. mcpSettings.allowedAddresses 必须显式配置容器 host:port（不带 http://）
# 4. 坚持「统一对话 + 默认激活 Skill + MCP 底座」，保持 interface.agents: false
"""

FAST_ENDPOINT_NAME = "行内大模型-快速"
THINK_ENDPOINT_NAME = "行内大模型-思考"

FAST_SPEC_NAME = "fast-mode"
FAST_SPEC_LABEL = "快速"
FAST_MODEL_LABEL = "OneChat · 快速"
FAST_SPEC_DESC = "默认推荐 · 响应极快，适合日常问答、文档写作与工具调用"

THINK_SPEC_NAME = "think-mode"
THINK_SPEC_LABEL = "思考"
THINK_MODEL_LABEL = "OneChat · 思考"
THINK_SPEC_DESC = "深度推理 · 适合复杂表格规则核查、多步分析与长报告"

DEFAULT_PROMPT_PREFIX = (
    "你是 OneChat，如皋农商银行行内专属智能助手。回答问题时请始终以「OneChat」自称，"
    "不要自称 RgOne 或底层模型名称，简洁专业地协助员工完成问答、写作、数据分析与行内业务系统工具调用。"
)
DEFAULT_TOKEN_CONFIG = {"prompt": 0, "completion": 0, "context": 1000000}


def _load_yaml_data(config_path: Path) -> Tuple[Any, bool]:
    text = config_path.read_text(encoding="utf-8")
    if RuamelYAML is not None:
        ry = RuamelYAML()
        ry.preserve_quotes = True
        return ry.load(text), True
    if yaml is not None:
        return yaml.safe_load(text), False
    raise RuntimeError("当前 Python 环境缺少 PyYAML / ruamel.yaml，无法安全解析 librechat.yaml")


def _dump_yaml_data(data: Any, used_ruamel: bool) -> str:
    if used_ruamel and RuamelYAML is not None:
        from io import StringIO

        ry = RuamelYAML()
        ry.preserve_quotes = True
        ry.indent(mapping=2, sequence=4, offset=2)
        buf = StringIO()
        ry.dump(data, buf)
        out = buf.getvalue()
        if "rgone-nginx-1:8089" not in out or "converge-models.py" not in out:
            return HEADER_COMMENT + "\n" + out
        return out
    assert yaml is not None
    body = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
        width=120,
    )
    return HEADER_COMMENT + "\n" + body


def _resolve_model_unique(
    candidates: List[str],
    keyword: str,
    explicit: Optional[str],
    role_label: str,
) -> str:
    if explicit and explicit.strip():
        chosen = explicit.strip()
        if candidates and chosen not in candidates:
            print(
                f"[WARN] 显式指定的 {role_label} 模型 '{chosen}' 不在原 models.default 列表 {candidates} 中，将按显式值写入。",
                file=sys.stderr,
            )
        return chosen

    matches = [m for m in candidates if keyword in m]
    if len(matches) == 1:
        return matches[0]
    if len(matches) == 0:
        raise ValueError(
            f"无法自动匹配 {role_label} 模型（关键字 '{keyword}' 命中 0 个）。"
            f"当前配置模型列表：{candidates}。请显式传入对应参数（--fast-model / --think-model）。"
        )
    raise ValueError(
        f"自动匹配 {role_label} 模型存在歧义（关键字 '{keyword}' 命中 {len(matches)} 个：{matches}）。"
        f"当前配置模型列表：{candidates}。请显式传入对应参数（--fast-model / --think-model）。"
    )


def _build_endpoint(
    template_ep: Dict[str, Any],
    *,
    name: str,
    model_id: str,
    disable_thinking: bool,
    old_token_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    ep: Dict[str, Any] = {
        "name": name,
        "apiKey": str(template_ep.get("apiKey") or "dummy-proxy-auth"),
        "baseURL": str(template_ep.get("baseURL") or "http://rgone-nginx-1:8089/v1"),
    }
    if isinstance(template_ep.get("headers"), dict):
        ep["headers"] = copy.deepcopy(dict(template_ep["headers"]))
    if disable_thinking:
        ep["addParams"] = {"chat_template_kwargs": {"enable_thinking": False}}
    ep["models"] = {
        "default": [model_id],
        "fetch": False,
    }
    ep["titleConvo"] = True
    ep["titleModel"] = model_id
    ep["summarize"] = bool(template_ep.get("summarize", False))
    if "maxToolResultChars" in template_ep:
        ep["maxToolResultChars"] = template_ep["maxToolResultChars"]
    else:
        ep["maxToolResultChars"] = 100000

    raw_tc = old_token_cfg.get(model_id)
    ep["tokenConfig"] = {
        model_id: copy.deepcopy(dict(raw_tc)) if isinstance(raw_tc, dict) else dict(DEFAULT_TOKEN_CONFIG)
    }
    return ep


def converge_config(
    data: Any,
    *,
    fast_model: Optional[str] = None,
    think_model: Optional[str] = None,
) -> Tuple[Any, Dict[str, Any]]:
    if not isinstance(data, dict):
        raise ValueError("librechat.yaml 根节点必须是对象映射")

    endpoints = data.get("endpoints")
    custom_list = endpoints.get("custom") if isinstance(endpoints, dict) else None
    if not isinstance(custom_list, list) or not custom_list:
        raise ValueError("未找到 endpoints.custom[0] 配置段")

    primary_ep = custom_list[0]
    existing_models: List[str] = []
    old_token_cfg: Dict[str, Any] = {}
    for ep in custom_list:
        if not isinstance(ep, dict):
            continue
        m_cfg = ep.get("models")
        if isinstance(m_cfg, dict):
            for m in m_cfg.get("default") or []:
                ms = str(m).strip()
                if ms and ms not in existing_models:
                    existing_models.append(ms)
        tc = ep.get("tokenConfig")
        if isinstance(tc, dict):
            for k, v in tc.items():
                if isinstance(v, dict):
                    old_token_cfg[str(k)] = v

    chosen_fast = _resolve_model_unique(existing_models, "3.6", fast_model, "快速(fast)")
    chosen_think = _resolve_model_unique(existing_models, "3.8", think_model, "思考(think)")

    # 1. 拆分为「快速（关思考）」与「思考（开思考）」双通道端点
    endpoints["custom"] = [
        _build_endpoint(
            primary_ep,
            name=FAST_ENDPOINT_NAME,
            model_id=chosen_fast,
            disable_thinking=True,
            old_token_cfg=old_token_cfg,
        ),
        _build_endpoint(
            primary_ep,
            name=THINK_ENDPOINT_NAME,
            model_id=chosen_think,
            disable_thinking=False,
            old_token_cfg=old_token_cfg,
        ),
    ]

    # 2. 保留 interface.agents: false
    iface = data.get("interface")
    if isinstance(iface, dict):
        iface["agents"] = False

    # 3. 收敛 modelSpecs（enforce: true + addedEndpoints: [] 隐藏多余二级菜单）
    old_specs = data.get("modelSpecs") if isinstance(data.get("modelSpecs"), dict) else {}
    old_specs["enforce"] = True
    old_specs["prioritize"] = True
    old_specs["addedEndpoints"] = []
    old_specs["list"] = [
        {
            "name": FAST_SPEC_NAME,
            "label": FAST_SPEC_LABEL,
            "description": FAST_SPEC_DESC,
            "iconURL": "/assets/onechat-fast.png",
            "default": True,
            "showOnLanding": False,
            "mcpServers": ["ach"],
            "preset": {
                "endpoint": FAST_ENDPOINT_NAME,
                "model": chosen_fast,
                "modelLabel": FAST_MODEL_LABEL,
                "promptPrefix": DEFAULT_PROMPT_PREFIX,
            },
        },
        {
            "name": THINK_SPEC_NAME,
            "label": THINK_SPEC_LABEL,
            "description": THINK_SPEC_DESC,
            "iconURL": "/assets/onechat-think.png",
            "default": False,
            "showOnLanding": False,
            "mcpServers": ["ach"],
            "preset": {
                "endpoint": THINK_ENDPOINT_NAME,
                "model": chosen_think,
                "modelLabel": THINK_MODEL_LABEL,
                "promptPrefix": DEFAULT_PROMPT_PREFIX,
            },
        },
    ]
    data["modelSpecs"] = old_specs

    summary = {
        "previous_models": existing_models,
        "fast_model": chosen_fast,
        "think_model": chosen_think,
        "removed_models": [m for m in existing_models if m not in {chosen_fast, chosen_think}],
    }
    return data, summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="收敛 OneChat（LibreChat）模型配置为快速/思考双通道")
    parser.add_argument(
        "--config",
        default="/home/projects/librechat/librechat.yaml",
        help="librechat.yaml 文件路径",
    )
    parser.add_argument("--fast-model", "--lite-model", dest="fast_model", default=None, help="显式指定「快速（关思考）」模型 ID（默认按 3.6 唯一匹配）")
    parser.add_argument("--think-model", "--pro-model", dest="think_model", default=None, help="显式指定「思考（开思考）」模型 ID（默认按 3.8 唯一匹配）")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--dry-run", action="store_true", help="仅预览变更 diff（默认）")
    mode_group.add_argument("--apply", action="store_true", help="先备份 .bak.<时间戳> 后写入配置")
    args = parser.parse_args(argv)

    config_path = Path(args.config)
    if not config_path.is_file():
        print(f"[ERROR] 配置文件不存在: {config_path}", file=sys.stderr)
        return 1

    original_text = config_path.read_text(encoding="utf-8")
    try:
        data, used_ruamel = _load_yaml_data(config_path)
        updated_data, summary = converge_config(
            data,
            fast_model=args.fast_model,
            think_model=args.think_model,
        )
        new_text = _dump_yaml_data(updated_data, used_ruamel)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    print(f"[INFO] 目标文件: {config_path}")
    print(f"[INFO] 原模型列表: {summary['previous_models']}")
    print(f"[INFO] {FAST_SPEC_LABEL} ({FAST_SPEC_NAME}, 关思考) -> {summary['fast_model']}")
    print(f"[INFO] {THINK_SPEC_LABEL} ({THINK_SPEC_NAME}, 开思考) -> {summary['think_model']}")
    print(f"[INFO] 下架模型: {summary['removed_models']}")

    diff_lines = list(
        difflib.unified_diff(
            original_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"{config_path.name} (before)",
            tofile=f"{config_path.name} (after)",
        )
    )
    if diff_lines:
        print("".join(diff_lines))
    else:
        print("[INFO] 配置已处于收敛状态，无差异。")

    if not args.apply:
        print("[DRY-RUN] 未写入任何文件。核对无误后请添加 --apply 执行备份与落盘。")
        return 0

    ts_tag = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = config_path.with_name(f"{config_path.name}.bak.{ts_tag}")
    shutil.copy2(config_path, backup_path)
    config_path.write_text(new_text, encoding="utf-8")
    print(f"[OK] 已生成备份: {backup_path}")
    print(f"[OK] 已写入收敛配置: {config_path}")
    print("[NEXT] 请重启 LibreChat 生效：docker-compose -f compose.librechat.yaml --env-file .env.librechat restart librechat")
    return 0


if __name__ == "__main__":
    sys.exit(main())
