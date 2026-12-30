#!/usr/bin/env bash
# Build the Claude Desktop extension (dist/runway-<version>.mcpb).
#
# The bundle carries no Python code of its own: manifest.json starts the server
# with `uvx --from runway-mcp==<version>`, exactly like the Claude Code plugin,
# so it must be built from a version that is on PyPI. server.py goes in only
# because the manifest format requires an entry_point file to exist.
#
#   scripts/build_mcpb.sh            # needs node (npx)
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
version="$(python3 -c "import tomllib,pathlib;print(tomllib.loads(pathlib.Path('$root/pyproject.toml').read_text())['project']['version'])")"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT

cp "$root/manifest.json" "$root/server.py" "$root/LICENSE" "$stage/"
cp "$root/plugins/runway/.claude-plugin/icon.png" "$stage/icon.png"
mkdir -p "$root/dist"
out="$root/dist/runway-$version.mcpb"

npx -y @anthropic-ai/mcpb@2.1.2 validate "$stage/manifest.json"
npx -y @anthropic-ai/mcpb@2.1.2 pack "$stage" "$out"
echo "$out"
