#!/usr/bin/env python3
"""Packaged notes tool-path smoke via fake OpenAI-compatible model.

Path: message -> approval -> notes.import_obsidian (workspace-contained) ->
notes.find -> final -> archive entities query. Uses a temp fixture vault unless
HELLEN_NOTES_VAULT points to an existing Obsidian vault (e.g. Book1).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = Path(os.environ.get("HELLEN_RUNTIME_DIST", ROOT / "runtime-dist" / "hellen-runtime"))


class ModelHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        messages = body.get("messages", [])
        tool_msgs = [m for m in messages if isinstance(m, dict) and m.get("role") == "tool"]
        if len(tool_msgs) == 0:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-notes-import",
                        "type": "function",
                        "function": {
                            "name": "notes.import_obsidian",
                            "arguments": json.dumps({"path": ".", "dry_run": False}),
                        },
                    }
                ],
            }
        elif len(tool_msgs) == 1:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-notes-find",
                        "type": "function",
                        "function": {
                            "name": "notes.find",
                            "arguments": json.dumps({"limit": 10}),
                        },
                    }
                ],
            }
        else:
            message = {"role": "assistant", "content": "notes imported"}
        payload = json.dumps(
            {
                "choices": [{"message": message}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


def _make_fixture_vault(root: Path) -> None:
    templates = root / "00_Project" / "00_Templates"
    characters = root / "02_Characters" / "00_Main"
    templates.mkdir(parents=True)
    characters.mkdir(parents=True)
    (templates / "template_character.md").write_text(
        "---\ntype: character\nversion: '1'\n---\n<%* /* legacy templater js */ %>\n",
        encoding="utf-8",
    )
    (characters / "01_Test.md").write_text(
        "---\nid: 02.00.01\nname: Test Hero\ntype: character\nstatus: draft\n"
        "tags:\n  - character\n---\n## Основное\n- **Роль**: герой\n",
        encoding="utf-8",
    )


def main() -> int:
    if not RUNTIME.exists():
        print(f"missing runtime: {RUNTIME}", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="hellen-notes-tool-e2e-"))
    env_vault = os.environ.get("HELLEN_NOTES_VAULT", "").strip()
    if env_vault:
        vault = Path(env_vault).expanduser().resolve()
        if not vault.is_dir():
            print(f"vault not found: {vault}", file=sys.stderr)
            shutil.rmtree(tmp, ignore_errors=True)
            return 2
        cwd = vault
        expected_min = 100
    else:
        vault = tmp / "vault"
        vault.mkdir()
        _make_fixture_vault(vault)
        cwd = vault
        expected_min = 1
    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    env = dict(
        os.environ,
        HELLEN_MODEL_URL=f"http://127.0.0.1:{port}/v1/chat/completions",
        HELLEN_MODEL_MODEL="test-model",
        PYTHONUNBUFFERED="1",
    )
    child = subprocess.Popen(
        [str(RUNTIME), "--data-dir", str(tmp / "data")],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        assert child.stdout is not None
        ready = json.loads(child.stdout.readline())
        api = ready["api_url"]
        token = ready["token"]

        def req(path: str, payload: dict | None = None, method: str = "GET") -> tuple[int, dict]:
            data = json.dumps(payload).encode() if payload is not None else None
            headers = {"Authorization": f"Bearer {token}", "X-Hellen-Api": "1"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            request = urllib.request.Request(api + path, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.loads(error.read().decode() or "{}")

        status, caps = req("/api/v1/capabilities")
        assert status == 200, caps
        model_key = caps["models"][0]["key"]
        status, role = req(
            "/api/v1/roles",
            {
                "id": "role-notes",
                "model": model_key,
                "tools": ["archive.write", "archive.read", "workspace.read"],
                "persona": "notes packaged smoke",
            },
            "POST",
        )
        assert status == 201, role
        status, session = req("/api/v1/sessions", {"role": "role-notes", "cwd": str(cwd)}, "POST")
        assert status == 201, session
        sid = session["id"]
        status, approval_required = req(
            f"/api/v1/sessions/{sid}/messages", {"text": "import notes"}, "POST"
        )
        assert status == 409 and approval_required.get("code") == "approval_required", approval_required
        approval_id = approval_required["approval_id"]
        status, _ = req(f"/api/v1/approvals/{approval_id}/approve", {}, "POST")
        assert status == 200
        status, sent = req(
            f"/api/v1/sessions/{sid}/messages",
            {"text": "import notes", "approval_id": approval_id},
            "POST",
        )
        assert status == 200, sent
        status, entities = req("/api/v1/archives/legacy/entities?limit=1000")
        assert status == 200, entities
        items = entities.get("entities", [])
        note_kinds = {
            "hellen.notes.template",
            "hellen.notes.note",
            "hellen.notes.link",
        }
        notes = []
        for e in items:
            kind = str(e.get("kind", ""))
            if kind in {
                "hellen.notes.template",
                "hellen.notes.link",
                "hellen.notes.template_application",
            }:
                continue
            if kind == "hellen.notes.note" or kind.startswith("hellen.notes."):
                notes.append(e)
        assert len(notes) >= expected_min, (len(notes), expected_min)
        status, history = req(f"/api/v1/sessions/{sid}/history")
        assert status == 200, history
        text = json.dumps(history, ensure_ascii=False)
        assert "notes.import_obsidian" in text and "notes.find" in text, text[:1000]
        print(
            json.dumps(
                {
                    "ok": True,
                    "vault": str(vault),
                    "notes": len(notes),
                    "templates": sum(1 for e in items if e.get("kind") == "hellen.notes.template"),
                    "kinds": sorted({str(e.get("kind")) for e in notes})[:8],
                    "approval_id": approval_id,
                },
                ensure_ascii=False,
            )
        )
        return 0
    finally:
        child.send_signal(signal.SIGTERM)
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
