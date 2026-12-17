"""Measure a Cursor Cloud Agent without a repo, with anyfield as MCP server.

How long until the first answer: a new agent (cold), a follow-up at once (warm),
and follow-ups after pauses. Also whether the agent reaches anyfield (`get_state`).
Not part of the product; see README, "KI-Chat".

    export CURSOR_API_KEY=...            # grok.com/dashboard/api-keys
    export ANYFIELD_TOKEN=...            # optional: an access token for app.anyfield.net/mcp
    uv run scripts/agent_spike.py <session_key> [--pauses 0,600,1800] [--model <id>]

Without ANYFIELD_TOKEN the agent runs without anyfield (latency only). An
AuthKit token lives 5 minutes: for pauses, pass a fresh one per run with
--token-file (read again before every message).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

API = "https://api.cursor.com/v1"
MCP_URL = "https://app.anyfield.net/mcp"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("session_key")
    p.add_argument("--pauses", default="0,600,1800", help="seconds before each follow-up")
    p.add_argument("--model", default=None)
    p.add_argument("--token-file", type=Path, default=None)
    args = p.parse_args()

    key = os.environ.get("CURSOR_API_KEY") or sys.exit("CURSOR_API_KEY is not set")
    client = httpx.Client(headers={"Authorization": f"Bearer {key}"}, timeout=httpx.Timeout(30, read=None))

    def token() -> str | None:
        if args.token_file:
            return args.token_file.read_text().strip()
        return os.environ.get("ANYFIELD_TOKEN")

    def body(text: str) -> dict:
        b: dict = {"prompt": {"text": text}}
        if args.model:
            b["model"] = {"id": args.model}
        if t := token():
            b["mcpServers"] = [
                {
                    "name": "anyfield",
                    "type": "http",
                    "url": MCP_URL,
                    "headers": {"Authorization": f"Bearer {t}"},
                }
            ]
        return b

    ask = (
        f"You work in the anyfield session `{args.session_key}`. Call the anyfield MCP tool `get_state` "
        "with this session_key and answer in one sentence: which phantom is selected? If you cannot "
        "reach the tool, say so and why."
    )
    t0 = time.monotonic()
    r = client.post(f"{API}/agents", json=body(ask))
    check(r)
    created = r.json()
    agent_id, run_id = created["agent"]["id"], created["run"]["id"]
    print(f"agent {agent_id}")
    measure(client, agent_id, run_id, t0, "cold")

    for i, pause in enumerate(int(s) for s in args.pauses.split(",") if s):
        if pause:
            print(f"... waiting {pause} s")
            time.sleep(pause)
        t0 = time.monotonic()
        r = client.post(f"{API}/agents/{agent_id}/runs", json=body("Same question again, one sentence."))
        check(r)
        measure(client, agent_id, r.json()["run"]["id"], t0, f"follow-up {i + 1} after {pause} s")

    print(f"delete with: curl -X DELETE {API}/agents/{agent_id} -H 'Authorization: Bearer $CURSOR_API_KEY'")


def check(r: httpx.Response) -> None:
    """Stop with Cursor's own message on an error."""
    if r.is_error:
        sys.exit(f"{r.request.method} {r.request.url}: {r.status_code} {r.text}")


def measure(client: httpx.Client, agent_id: str, run_id: str, t0: float, label: str) -> None:
    first = None
    text, tools = "", []
    url = f"{API}/agents/{agent_id}/runs/{run_id}/stream"
    with client.stream("GET", url, headers={"Accept": "text/event-stream"}) as s:
        event = ""
        for line in s.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:] or "{}")
                if event == "assistant":
                    first = first or time.monotonic() - t0
                    text += data.get("text", "")
                elif event == "tool_call" and data.get("status") == "completed":
                    tools.append(data.get("name"))
                elif event == "error":
                    print(f"  error: {data}")
                elif event == "done":
                    break
    total = time.monotonic() - t0
    first_s = f"{first:.1f} s" if first is not None else "-"
    print(f"{label}: first text after {first_s}, done after {total:.1f} s, tools {tools}")
    print(f"  {text.strip()[:300]}")


if __name__ == "__main__":
    main()
