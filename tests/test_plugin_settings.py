"""The plugin's settings reach the server, and the server never touches the network.

Claude Code fills `${user_config.<key>}` in .mcp.json's env with the value the
user set (or the default from plugin.json). These tests do that substitution
from the real files and start the real server over stdio, so a renamed key,
a dropped env var or a parsing change breaks here first.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "runway"


def _plugin_json() -> dict:
    return json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())


def _server_env_template() -> dict[str, str]:
    mcp = json.loads((PLUGIN / ".mcp.json").read_text())
    return mcp["mcpServers"]["runway"]["env"]


def _fill(template: dict[str, str], values: dict[str, object]) -> dict[str, str]:
    """Substitute ${user_config.key} the way Claude Code does: values as text."""
    defaults = {k: v.get("default") for k, v in _plugin_json()["userConfig"].items()}

    def one(match: re.Match) -> str:
        key = match.group(1)
        value = values.get(key, defaults[key])
        return "" if value is None else str(value)

    return {
        name: re.sub(r"\$\{user_config\.([a-z_]+)\}", one, text)
        for name, text in template.items()
    }


async def _status(extra_env: dict[str, str]) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    home = tempfile.mkdtemp(prefix="runway-settings-")
    env = dict(os.environ)
    env.pop("RUNWAY_DB_PATH", None)
    env.pop("RUNWAY_FOLLOW_UP_DAYS", None)
    env.update({"HOME": home, "USERPROFILE": home})
    env.update(extra_env)
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "server"], env=env, cwd=str(ROOT)
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("runway_status", {})
            data = result.structuredContent or json.loads(result.content[0].text)
            return {"home": home, **data.get("result", data)}


def _run(extra_env: dict[str, str]) -> dict:
    return asyncio.run(_status(extra_env))


def test_every_setting_is_passed_to_the_server():
    keys = set(_plugin_json()["userConfig"])
    used = set(
        re.findall(r"\$\{user_config\.([a-z_]+)\}", json.dumps(_server_env_template()))
    )
    assert keys == used == {"db_path", "follow_up_after_days"}


def test_configured_settings_reach_runway_status(tmp_path):
    target = tmp_path / "search" / "jobs.db"
    status = _run(
        _fill(
            _server_env_template(), {"db_path": str(target), "follow_up_after_days": 5}
        )
    )
    assert status["db_path"] == str(target)
    assert status["settings"] == {
        "follow_up_after_days": 5,
        "db_path_source": "setting",
    }
    assert target.exists()
    assert status["warnings"] == [] or all("empty" in w for w in status["warnings"])


def test_defaults_give_the_default_path_and_ten_days():
    status = _run(_fill(_server_env_template(), {}))
    expected = Path(status["home"]) / ".config" / "runway-mcp" / "runway.db"
    assert status["db_path"] == str(expected)
    assert status["settings"] == {
        "follow_up_after_days": 10,
        "db_path_source": "default",
    }
    assert status["warnings"] == []


def test_a_float_from_a_number_setting_is_accepted():
    status = _run(_fill(_server_env_template(), {"follow_up_after_days": 14.0}))
    assert status["settings"]["follow_up_after_days"] == 14


def test_unsubstituted_placeholders_fall_back_to_defaults():
    status = _run(dict(_server_env_template()))
    expected = Path(status["home"]) / ".config" / "runway-mcp" / "runway.db"
    assert status["db_path"] == str(expected)
    assert status["settings"]["follow_up_after_days"] == 10


_NETWORK_MODULES = {
    "socket",
    "ssl",
    "urllib.request",
    "http.client",
    "httpx",
    "requests",
    "aiohttp",
    "urllib3",
    "webbrowser",
}


@pytest.mark.parametrize(
    "path",
    [ROOT / "server.py", *sorted((ROOT / "tools").glob("*.py"))],
    ids=lambda p: p.name,
)
def test_server_code_imports_no_network_module(path):
    """The server never fetches job postings. Claude may; Runway's server may not."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
            imported.update(f"{node.module}.{alias.name}" for alias in node.names)
    hits = {
        m
        for m in imported
        for bad in _NETWORK_MODULES
        if m == bad or m.startswith(bad + ".")
    }
    assert not hits, f"{path.name} imports {sorted(hits)}"


def test_the_desktop_extension_offers_the_same_settings_as_the_plugin():
    """manifest.json (Claude Desktop) and the plugin must not drift apart."""
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == "0.3"  # what scripts/build_mcpb.sh validates
    assert "mcpb_version" not in manifest  # rejected by the current packer
    assert manifest["server"]["mcp_config"]["env"] == _server_env_template()
    assert set(manifest["user_config"]) == set(_plugin_json()["userConfig"])
    for key, spec in _plugin_json()["userConfig"].items():
        assert manifest["user_config"][key]["default"] == spec["default"], key
