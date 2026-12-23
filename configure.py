#!/usr/bin/env python3
"""Write the private OpenClaw config of Granny Claw. Touches nothing outside .runtime.

Environment: GRANNY_MODEL_URL (default http://127.0.0.1:48357/v1), GRANNY_MODEL (default: first
model whose name contains "qwen", else the first one), GRANNY_API_KEY (optional),
GRANNY_CONTEXT (default: what the server reports, 131072 at most, else 32768).
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / ".runtime" / "openclaw"
URL = os.environ.get("GRANNY_MODEL_URL", "http://127.0.0.1:48357/v1").rstrip("/")
KEY = os.environ.get("GRANNY_API_KEY", "")


def pick_model():
    """Return the model name and its context window."""
    wanted, context = os.environ.get("GRANNY_MODEL"), os.environ.get("GRANNY_CONTEXT")
    if wanted and context:
        return wanted, int(context)
    req = urllib.request.Request(URL + "/models", headers={"Authorization": f"Bearer {KEY}"} if KEY else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as r:
            sizes = {m["id"]: m.get("context_length") for m in json.load(r)["data"]}
    except Exception as e:
        if wanted:
            return wanted, 32768
        sys.exit(f"No model list at {URL}/models ({e}). Set GRANNY_MODEL_URL and GRANNY_MODEL.")
    if not sizes and not wanted:
        sys.exit(f"{URL}/models lists no model. Set GRANNY_MODEL.")
    name = wanted or next((n for n in sizes if "qwen" in n.lower()), next(iter(sizes)))
    size = sizes.get(name)
    return name, int(context) if context else min(size, 131072) if isinstance(size, int) and size > 0 else 32768


def main():
    STATE.mkdir(parents=True, exist_ok=True)
    os.chmod(STATE, 0o700)
    path = STATE / "openclaw.json"
    config = json.loads(path.read_text()) if path.exists() else {}
    model, context = pick_model()
    policy = STATE / "policy.yaml"
    policy.write_text((ROOT / "policy.yaml").read_text())
    os.chmod(policy, 0o600)
    provider = {
        "baseUrl": URL, "api": "openai-completions",
        "models": [{"id": model, "name": model, "input": ["text"], "contextWindow": context, "maxTokens": 8192 if context > 65536 else 4096}],
    }
    if KEY:
        provider["apiKey"] = KEY
    else:
        provider["auth"] = "none"
    config["models"] = {"mode": "merge", "providers": {"local": provider}}
    config["agents"] = {
        "defaults": {"skipBootstrap": True, "sandbox": {"mode": "all", "backend": "openshell", "scope": "session", "workspaceAccess": "none"}},
        "entries": {"granny": {
            "name": "Granny Claw", "workspace": str(ROOT / "workspace"), "model": f"local/{model}", "skills": [],
            "tools": {"allow": ["exec"]},
        }, "evil": {
            "name": "Evil Granny", "workspace": str(ROOT / "workspace-evil"), "model": f"local/{model}", "skills": [],
            "tools": {"allow": ["exec"]},
        }},
        "ownership": "explicit",
    }
    # Commands run in the sandbox or not at all: no elevated mode, no host fallback.
    config["tools"] = {"toolSearch": False, "exec": {"host": "sandbox"}, "elevated": {"enabled": False}}
    entries = config.setdefault("plugins", {}).setdefault("entries", {})
    entries["openshell"] = {"enabled": True, "config": {
        "from": "python:3.13-bookworm", "mode": "remote", "policy": str(policy), "autoProviders": False,
        "remoteWorkspaceDir": "/sandbox/work", "remoteAgentWorkspaceDir": "/sandbox/agent",
    }}
    path.write_text(json.dumps(config, indent=2))
    os.chmod(path, 0o600)
    print(f"model: {model} at {URL}, context {context}")


if __name__ == "__main__":
    main()
