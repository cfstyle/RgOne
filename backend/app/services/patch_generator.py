from __future__ import annotations
import re
import yaml
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.models.setting import SystemSetting
from backend.app.services.new_api_client import new_api_client


class PatchGenerator:
    """动态生成 DeepSeek Harness 的 cordis.patch.yml。"""

    @classmethod
    async def generate_cordis_patch_yaml(
        cls,
        db: Session,
        api_key: Optional[str] = None,
        public_base_url: str = "",
        mcp_url: Optional[str] = None,
        mcp_token: Optional[str] = None,
    ) -> str:
        """
        读取网关配置与模型列表，生成对应的客户端条目。
        MCP 条目依赖成功签发的个人凭证。
        """
        # 读取配置项
        s_url = db.query(SystemSetting).filter(SystemSetting.key == "new_api_base_url").first()
        base_url = (s_url.value if s_url and s_url.value else settings.NEW_API_BASE_URL).rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"

        s_pid = db.query(SystemSetting).filter(SystemSetting.key == "default_provider_id").first()
        provider_id = (s_pid.value if s_pid and s_pid.value else settings.DEFAULT_PROVIDER_ID).strip()

        s_pname = db.query(SystemSetting).filter(SystemSetting.key == "default_provider_name").first()
        provider_name = (s_pname.value if s_pname and s_pname.value else settings.DEFAULT_PROVIDER_NAME).strip()

        s_model = db.query(SystemSetting).filter(SystemSetting.key == "default_agent_model").first()
        default_model = (s_model.value if s_model and s_model.value else settings.DEFAULT_AGENT_MODEL).strip()

        # 生成环境变量名，如 new-api-1 -> NEW_API_1_API_KEY
        clean_env_name = re.sub(r"[^A-Za-z0-9]", "_", provider_id).upper()
        api_key_env = f"{clean_env_name}_API_KEY"

        # 获取可用模型列表
        models_data = await new_api_client.list_models()
        formatted_models: List[Dict[str, Any]] = []

        for m in models_data:
            mid = m.get("id", "")
            inputs = m.get("input", ["text"])
            formatted_models.append({
                "id": mid,
                "name": mid,
                "input": inputs,
            })

        base_items: List[Dict[str, Any]] = [
            {
                "id": "session-log-deepseek",
                "name": "@deepseek-ai/dsh-session-log-deepseek",
                "config": {"enabled": False},
            },
            {
                "id": "ui-chat",
                "name": "@deepseek-ai/dsh-client-ui-chat",
                "config": {"transcriptView": "standard", "performanceUsage": "detailed"},
            },
            {
                "id": "ui-settings",
                "name": "@deepseek-ai/dsh-client-ui-settings",
                "config": {"enabled": True},
            },
        ]
        model_ids = [model["id"] for model in formatted_models]
        model_items: List[Dict[str, Any]] = []
        if model_ids:
            model_items.append({
                "id": "llm-pi-ai",
                "name": "@deepseek-ai/dsh-llm-pi-ai",
                "config": {
                    "providers": {
                        provider_id: {
                            "displayName": provider_name,
                            "apiKeyEnv": api_key_env,
                            "api": "openai-completions",
                            "baseURL": base_url,
                            "models": formatted_models,
                        }
                    }
                },
            })
            model_items.append({
                "id": "agent-default-model",
                "name": "@deepseek-ai/dsh-agent-default-model",
                "config": {
                    "provider": provider_id,
                    "model": default_model if default_model in model_ids else model_ids[0],
                },
            })

        resolved_base = (public_base_url or settings.RGONE_PUBLIC_URL or "http://127.0.0.1:8000").strip().rstrip("/")
        portal_mcp_url = f"{resolved_base}/mcp/"
        hub_base = (settings.CAPABILITY_HUB_BASE_URL or "").strip().rstrip("/")
        issued_mcp_url = (mcp_url or "").strip()
        internal_mcp_url = f"{hub_base}/mcp" if hub_base else ""
        if not issued_mcp_url or issued_mcp_url.rstrip("/") in {internal_mcp_url, portal_mcp_url.rstrip("/")}:
            resolved_mcp_url = portal_mcp_url
        else:
            resolved_mcp_url = issued_mcp_url
        resolved_token = (mcp_token or "").strip()

        market_items: List[Dict[str, Any]] = [
            {
                "id": "plugin-market",
                "name": "@deepseek-ai/dsh-plugin-market",
                "config": {
                    "indexes": [f"{resolved_base}/market/index.json"],
                },
            },
            {
                "id": "plugin-manager",
                "name": "@deepseek-ai/dsh-plugin-manager",
                "config": {
                    "fallbackRegistries": [
                        "https://registry.npmmirror.com/",
                        f"{resolved_base}/npm",
                    ],
                },
            },
        ]

        mcp_items: List[Dict[str, Any]] = []
        if resolved_token:
            mcp_items.append({
                "insert": [
                    {
                        "id": "mcp-rgone-hub",
                        "name": "@deepseek-ai/dsh-mcp-client",
                        "config": {
                            "serverName": "rgone-hub",
                            "transport": "streamable-http",
                            "url": resolved_mcp_url,
                            "headers": {"Authorization": f"Bearer {resolved_token}"},
                        },
                    }
                ]
            })

        def _dump_section(comment: str, items: List[Dict[str, Any]], empty_note: str = "") -> str:
            if not items:
                return f"{comment}\n{empty_note}\n" if empty_note else ""
            dumped = yaml.safe_dump(
                items,
                allow_unicode=True,
                default_flow_style=False,
                sort_keys=False,
            ).rstrip()
            return f"{comment}\n{dumped}\n"

        sections = [
            _dump_section("# --- [1] 基础安全与界面体验（关闭公网日志上传） ---", base_items),
            _dump_section(
                "# --- [2] 行内大模型网关与默认模型配置 ---",
                model_items,
                "# 本次未取得模型目录，请保留已有模型配置，稍后重试。",
            ),
            _dump_section("# --- [3] 行内插件市场与更新源配置 ---", market_items),
            _dump_section("# --- [4] 行内 MCP 业务能力网关配置（含个人专属凭证，请勿外传） ---", mcp_items),
        ]
        yaml_content = "\n".join(s for s in sections if s)

        header_comment = (
            "# =====================================================================\n"
            "# DeepSeek Harness 内网配置补丁文件 (cordis.patch.yml)\n"
            "# 适用网关: 行内统一大模型平台 (new-api)\n"
            "# 使用方式:\n"
            "# 1. 在 DSH「设置」打开当前配置目录，先备份原有补丁。\n"
            "# 2. 已有自定义配置时按条目 ID 合并。在已有补丁中替换旧版 rgone-hub 的 mcp-client 条目。\n"
            "# 3. 重启 DSH，在「设置 → 模型」为行内提供商填入专属模型 API Key。\n"
            "# 含个人 MCP Token 的补丁请仅保存在自己的设备上。\n"
            "# =====================================================================\n\n"
        )

        return header_comment + yaml_content
