#!/usr/bin/env python3
"""Drive the vendored markdown-outline server over stdio exactly as a client does.

The unit tests exercise the parser; this proves the wire contract that
`.mcp.json` promises — initialize, tools/list, and one real call against this
repo's own docs — so a broken server is caught here rather than by an agent
mid-task.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "tools" / "markdown-outline" / "server.py"
EXPECTED_TOOLS = {"md_outline", "md_locate", "md_grep", "md_backlinks"}


def main() -> int:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "md_outline", "arguments": {"path": "docs"}},
        },
    ]
    proc = subprocess.run(
        [sys.executable, str(SERVER)],
        input="".join(json.dumps(r) + "\n" for r in requests),
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
    )
    replies = {}
    for line in proc.stdout.splitlines():
        if line.strip():
            msg = json.loads(line)
            replies[msg.get("id")] = msg

    failures = []
    if proc.returncode != 0:
        failures.append(f"server exited {proc.returncode}: {proc.stderr.strip()[:400]}")
    if 1 not in replies or "result" not in replies[1]:
        failures.append("no initialize result")
    names = {t["name"] for t in replies.get(2, {}).get("result", {}).get("tools", [])}
    missing = EXPECTED_TOOLS - names
    if missing:
        failures.append(f"tools/list is missing {sorted(missing)}")
    body = replies.get(3, {}).get("result", {}).get("content", [{}])[0].get("text", "")
    if "docs/decisions" not in body:
        failures.append("md_outline over docs/ did not report the decision notes")

    for line in failures:
        print(f"ERROR {line}")
    if failures:
        return 1
    print(f"mcp-check: ok, tools={sorted(names)}, outline={len(body.splitlines())} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
