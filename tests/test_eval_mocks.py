"""The eval suite's saved tool list must match the live server.

Evals run against mocks, and the mocks hand Claude the tool schemas saved in
_tools.json. A stale file would evaluate Claude against tools that no longer exist.
Regenerate with: uv run python scripts/build_eval_mocks.py
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import server

_TOOLS_JSON = (
    Path(__file__).resolve().parent.parent
    / "plugins"
    / "runway"
    / "evals"
    / "mocks"
    / "runway"
    / "_tools.json"
)


def test_saved_tool_schemas_match_the_live_server():
    live = {
        t.name: {"description": t.description, "inputSchema": t.inputSchema}
        for t in asyncio.run(server.mcp.list_tools())
    }
    saved = {
        t["name"]: {"description": t["description"], "inputSchema": t["inputSchema"]}
        for t in json.loads(_TOOLS_JSON.read_text(encoding="utf-8"))["tools"]
    }
    assert saved == live, "run: uv run python scripts/build_eval_mocks.py"
