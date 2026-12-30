from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "deploy" / "librechat" / "converge-models.py"
DIAGNOSE_PATH = Path(__file__).resolve().parents[2] / "deploy" / "librechat" / "diagnose-rollout.sh"


def _load_mod():
    spec = importlib.util.spec_from_file_location("converge_models", SCRIPT_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


SAMPLE_YAML = """version: 1.3.13
fileConfig:
  serverFileSizeLimit: 20
interface:
  agents: false
  modelSelect: true
endpoints:
  custom:
    - name: "行内大模型"
      apiKey: "dummy-proxy-auth"
      baseURL: "http://rgone-nginx-1:8089/v1"
      headers:
        Authorization: "Bearer {{LIBRECHAT_OPENID_ACCESS_TOKEN}}"
      models:
        default:
          - "Qwen3.7-Plus-VL-Thinking-INT8"
          - "Qwen3.8-27B-BF16"
          - "Qwen3.6-35B-A3B-BF16"
        fetch: false
      titleConvo: true
      titleModel: "Qwen3.7-Plus-VL-Thinking-INT8"
      tokenConfig:
        Qwen3.7-Plus-VL-Thinking-INT8:
          prompt: 0
          completion: 0
          context: 1000000
        Qwen3.8-27B-BF16:
          prompt: 0
          completion: 0
          context: 512000
mcpServers:
  ach:
    title: "One Hub"
    url: "http://ai-capability-hub-hub-core-1:8080/mcp/"
mcpSettings:
  allowedAddresses:
    - "ai-capability-hub-hub-core-1:8080"
"""


def test_converge_dry_run_does_not_modify_file(tmp_path):
    mod = _load_mod()
    cfg = tmp_path / "librechat.yaml"
    cfg.write_text(SAMPLE_YAML, encoding="utf-8")

    rc = mod.main(["--config", str(cfg), "--dry-run"])
    assert rc == 0
    assert cfg.read_text(encoding="utf-8") == SAMPLE_YAML
    assert list(tmp_path.glob("librechat.yaml.bak.*")) == []


def test_converge_apply_builds_fast_and_think_channels_with_enforce(tmp_path):
    mod = _load_mod()
    cfg = tmp_path / "librechat.yaml"
    cfg.write_text(SAMPLE_YAML, encoding="utf-8")

    rc = mod.main(["--config", str(cfg), "--apply"])
    assert rc == 0

    backups = list(tmp_path.glob("librechat.yaml.bak.*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == SAMPLE_YAML

    new_text = cfg.read_text(encoding="utf-8")
    assert "rgone-nginx-1:8089" in new_text
    assert "/mcp/" in new_text

    parsed = yaml.safe_load(new_text)
    custom_eps = parsed["endpoints"]["custom"]
    assert len(custom_eps) == 2

    fast_ep, think_ep = custom_eps[0], custom_eps[1]
    assert fast_ep["name"] == "行内大模型-快速"
    assert fast_ep["models"]["default"] == ["Qwen3.6-35B-A3B-BF16"]
    assert fast_ep["addParams"]["chat_template_kwargs"]["enable_thinking"] is False
    assert fast_ep["titleModel"] == "Qwen3.6-35B-A3B-BF16"

    assert think_ep["name"] == "行内大模型-思考"
    assert think_ep["models"]["default"] == ["Qwen3.8-27B-BF16"]
    assert "addParams" not in think_ep
    assert think_ep["tokenConfig"]["Qwen3.8-27B-BF16"]["context"] == 512000

    assert parsed["interface"]["agents"] is False
    assert parsed["fileConfig"]["serverFileSizeLimit"] == 20
    assert parsed["mcpServers"]["ach"]["url"] == "http://ai-capability-hub-hub-core-1:8080/mcp/"
    assert parsed["mcpSettings"]["allowedAddresses"] == ["ai-capability-hub-hub-core-1:8080"]

    assert parsed["modelSpecs"]["enforce"] is True
    assert parsed["modelSpecs"]["addedEndpoints"] == []
    specs = parsed["modelSpecs"]["list"]
    assert len(specs) == 2
    assert specs[0]["name"] == "fast-mode"
    assert specs[0]["label"] == "快速"
    assert specs[0]["iconURL"] == "/assets/onechat-fast.png"
    assert specs[0]["default"] is True
    assert specs[0]["preset"]["endpoint"] == "行内大模型-快速"
    assert specs[0]["preset"]["model"] == "Qwen3.6-35B-A3B-BF16"
    assert specs[0]["preset"]["modelLabel"] == "OneChat · 快速"
    assert "OneChat" in specs[0]["preset"]["promptPrefix"]

    assert specs[1]["name"] == "think-mode"
    assert specs[1]["label"] == "思考"
    assert specs[1]["iconURL"] == "/assets/onechat-think.png"
    assert specs[1]["default"] is False
    assert specs[1]["preset"]["endpoint"] == "行内大模型-思考"
    assert specs[1]["preset"]["model"] == "Qwen3.8-27B-BF16"
    assert specs[1]["preset"]["modelLabel"] == "OneChat · 思考"
    assert "OneChat" in specs[1]["preset"]["promptPrefix"]


def test_converge_rejects_missing_or_ambiguous_candidates(tmp_path):
    mod = _load_mod()
    # 缺失 3.6 模型
    missing_cfg = tmp_path / "missing.yaml"
    missing_cfg.write_text(SAMPLE_YAML.replace("Qwen3.6-35B-A3B-BF16", "DeepSeek-V4"), encoding="utf-8")
    assert mod.main(["--config", str(missing_cfg), "--apply"]) == 2
    assert "Qwen3.7-Plus-VL-Thinking-INT8" in missing_cfg.read_text(encoding="utf-8")

    # 多个 3.8 模型产生歧义
    amb_cfg = tmp_path / "amb.yaml"
    amb_cfg.write_text(SAMPLE_YAML.replace("Qwen3.7-Plus-VL-Thinking-INT8", "Qwen3.8-Other"), encoding="utf-8")
    assert mod.main(["--config", str(amb_cfg), "--apply"]) == 2
    assert "Qwen3.8-Other" in amb_cfg.read_text(encoding="utf-8")


def test_diagnose_script_is_lf_and_redacts_secrets():
    raw_bytes = DIAGNOSE_PATH.read_bytes()
    assert b"\r\n" not in raw_bytes, "diagnose-rollout.sh 必须使用 LF 换行符"
    text = raw_bytes.decode("utf-8")
    assert "redact_stream" in text
    assert "***REDACTED***" in text
    assert "[CONFIGURED]" in text
    assert "--emp" in text
