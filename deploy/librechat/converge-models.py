#!/usr/bin/env python3
"""OneChat（LibreChat）模型收敛安全迁移脚本。

目标：
- 下架 3.7 等不稳定模型，收敛为 2 个场景化入口：
  - pro-mode  -> 专业模式（推荐）（default: true，默认 3.8 模型）
  - lite-mode -> 轻量模式（更快）（default: false，默认 3.6 模型）
- 强制候选唯一性校验：未显式传入 --pro-model / --lite-model 时，若匹配 0 个或 >1 个候选立即报错退出。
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

HEADER_COMMENT = """# OneChat（LibreChat）生产配置（已通过 converge-models.py 收敛为双模式）
# 关键内网避坑约束：
# 1. endpoints.custom[0].apiKey 为必填占位，实际鉴权由 rgone-nginx-1:8089 按 OIDC Token 换为个人 sk-...
# 2. mcpServers.ach.url 必须使用字面量完整路径且保留末尾斜杠 /mcp/（防 307 重定向被 SSRF 拦截）
# 3. mcpSettings.allowedAddresses 必须显式配置容器 host:port（不带 http://）
# 4. 坚持「统一对话 + 默认激活 Skill + MCP 底座」，保持 interface.agents: false
"""

PRO_SPEC_NAME = "pro-mode"
PRO_SPEC_LABEL = "专业模式（推荐）"
PRO_SPEC_DESC = "默认推荐 · 适合 Excel 表格处理、业务分析与工具调用"

LITE_SPEC_NAME = "lite-mode"
LITE_SPEC_LABEL = "轻量模式（更快）"
LITE_SPEC_DESC = "响应更快 · 适合轻量问答与文案润色"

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
            f"当前配置模型列表：{candidates}。请显式传入对应参数（--pro-model / --lite-model）。"
        )
    raise ValueError(
        f"自动匹配 {role_label} 模型存在歧义（关键字 '{keyword}' 命中 {len(matches)} 个：{matches}）。"
        f"当前配置模型列表：{candidates}。请显式传入对应参数（--pro-model / --lite-model）。"
    )


def converge_config(
    data: Any,
    *,
    pro_model: Optional[str] = None,
    lite_model: Optional[str] = None,
) -> Tuple[Any, Dict[str, Any]]:
    if not isinstance(data, dict):
        raise ValueError("librechat.yaml 根节点必须是对象映射")

    endpoints = data.get("endpoints")
    custom_list = endpoints.get("custom") if isinstance(endpoints, dict) else None
    if not isinstance(custom_list, list) or not custom_list:
        raise ValueError("未找到 endpoints.custom[0] 配置段")

    primary_ep = custom_list[0]
    endpoint_name = str(primary_ep.get("name") or "行内大模型")
    models_cfg = primary_ep.get("models")
    if not isinstance(models_cfg, dict):
        raise ValueError("未找到 endpoints.custom[0].models 配置段")

    existing_models = [str(m).strip() for m in (models_cfg.get("default") or []) if str(m).strip()]
    chosen_pro = _resolve_model_unique(existing_models, "3.8", pro_model, "专业模式(pro)")
    chosen_lite = _resolve_model_unique(existing_models, "3.6", lite_model, "轻量模式(lite)")
    if chosen_pro == chosen_lite:
        raise ValueError(f"专业模式与轻量模式不能指向同一模型：{chosen_pro}")

    # 1. 收敛 models.default 与 titleModel（轻量模型加速标题生成）
    models_cfg["default"] = [chosen_pro, chosen_lite]
    models_cfg["fetch"] = False
    primary_ep["titleConvo"] = True
    primary_ep["titleModel"] = chosen_lite

    # 2. 同步收敛 tokenConfig（保留已有模型配额设置，移除下架模型）
    old_token_cfg = primary_ep.get("tokenConfig") if isinstance(primary_ep.get("tokenConfig"), dict) else {}
    new_token_cfg: Dict[str, Any] = {}
    for mid in (chosen_pro, chosen_lite):
        raw_tc = old_token_cfg.get(mid)
        new_token_cfg[mid] = copy.deepcopy(dict(raw_tc)) if isinstance(raw_tc, dict) else dict(DEFAULT_TOKEN_CONFIG)
    primary_ep["tokenConfig"] = new_token_cfg

    # 3. 保留 interface.agents: false
    iface = data.get("interface")
    if isinstance(iface, dict):
        iface["agents"] = False

    # 4. 收敛 modelSpecs.list（name 严格使用纯 ASCII slug，label 使用场景化中文）
    old_specs = data.get("modelSpecs") if isinstance(data.get("modelSpecs"), dict) else {}
    old_specs["enforce"] = bool(old_specs.get("enforce", False))
    old_specs["prioritize"] = True
    old_specs["addedEndpoints"] = [endpoint_name]
    old_specs["list"] = [
        {
            "name": PRO_SPEC_NAME,
            "label": PRO_SPEC_LABEL,
            "description": PRO_SPEC_DESC,
            "default": True,
            "showOnLanding": False,
            "mcpServers": ["ach"],
            "preset": {
                "endpoint": endpoint_name,
                "model": chosen_pro,
                "modelLabel": PRO_SPEC_LABEL,
            },
        },
        {
            "name": LITE_SPEC_NAME,
            "label": LITE_SPEC_LABEL,
            "description": LITE_SPEC_DESC,
            "default": False,
            "showOnLanding": False,
            "mcpServers": ["ach"],
            "preset": {
                "endpoint": endpoint_name,
                "model": chosen_lite,
                "modelLabel": LITE_SPEC_LABEL,
            },
        },
    ]
    data["modelSpecs"] = old_specs

    summary = {
        "previous_models": existing_models,
        "pro_model": chosen_pro,
        "lite_model": chosen_lite,
        "title_model": chosen_lite,
        "removed_models": [m for m in existing_models if m not in {chosen_pro, chosen_lite}],
    }
    return data, summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="收敛 OneChat（LibreChat）模型配置为双模式")
    parser.add_argument(
        "--config",
        default="/home/projects/librechat/librechat.yaml",
        help="librechat.yaml 文件路径",
    )
    parser.add_argument("--pro-model", default=None, help="显式指定「专业模式（推荐）」对应的真实模型 ID（默认按 3.8 唯一匹配）")
    parser.add_argument("--lite-model", default=None, help="显式指定「轻量模式（更快）」对应的真实模型 ID（默认按 3.6 唯一匹配）")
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
            pro_model=args.pro_model,
            lite_model=args.lite_model,
        )
        new_text = _dump_yaml_data(updated_data, used_ruamel)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    print(f"[INFO] 目标文件: {config_path}")
    print(f"[INFO] 原模型列表: {summary['previous_models']}")
    print(f"[INFO] {PRO_SPEC_LABEL} ({PRO_SPEC_NAME}) -> {summary['pro_model']}")
    print(f"[INFO] {LITE_SPEC_LABEL} ({LITE_SPEC_NAME}) -> {summary['lite_model']}")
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
