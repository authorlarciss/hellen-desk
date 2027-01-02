#!/usr/bin/env python3
"""Packaged media unsorted agent-flow smoke.

Path: import inbox photo (needs_review) -> approval -> query entity ->
second turn media.update classify curated -> approval -> verify facets.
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
STATE: dict[str, object] = {"update": None}


class ModelHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        messages = body.get("messages", [])
        tool_msgs = [m for m in messages if isinstance(m, dict) and m.get("role") == "tool"]
        update = STATE.get("update")
        if tool_msgs:
            message = {"role": "assistant", "content": "done"}
        elif isinstance(update, dict):
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-media-update",
                        "type": "function",
                        "function": {"name": "media.update", "arguments": json.dumps(update)},
                    }
                ],
            }
        else:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-media-import",
                        "type": "function",
                        "function": {
                            "name": "media.import",
                            "arguments": json.dumps(
                                {
                                    "path": "inbox",
                                    "dry_run": False,
                                    "copy_files": True,
                                    "probe": True,
                                    "thumbnails": True,
                                }
                            ),
                        },
                    }
                ],
            }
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


def main() -> int:
    if not RUNTIME.exists():
        print(f"missing runtime: {RUNTIME}", file=sys.stderr)
        return 2
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("ffmpeg unavailable: skip media unsorted smoke", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="hellen-media-unsorted-"))
    work = tmp / "work"
    (work / "inbox").mkdir(parents=True)
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=32x24",
            "-frames:v",
            "1",
            str(work / "inbox" / "mystery.png"),
        ],
        check=True,
    )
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

        def approved_message(sid: str, text: str) -> None:
            status, required = req(f"/api/v1/sessions/{sid}/messages", {"text": text}, "POST")
            assert status == 409 and required.get("code") == "approval_required", required
            approval_id = required["approval_id"]
            status, _ = req(f"/api/v1/approvals/{approval_id}/approve", {}, "POST")
            assert status == 200
            status, sent = req(
                f"/api/v1/sessions/{sid}/messages",
                {"text": text, "approval_id": approval_id},
                "POST",
            )
            assert status == 200, sent

        status, caps = req("/api/v1/capabilities")
        assert status == 200, caps
        model_key = caps["models"][0]["key"]
        status, _ = req(
            "/api/v1/roles",
            {
                "id": "role-unsorted",
                "model": model_key,
                "tools": ["archive.write", "archive.read", "workspace.read"],
                "persona": "media unsorted smoke",
            },
            "POST",
        )
        assert status == 201
        status, session = req("/api/v1/sessions", {"role": "role-unsorted", "cwd": str(work)}, "POST")
        assert status == 201, session
        sid = session["id"]
        approved_message(sid, "import inbox")
        status, entities = req("/api/v1/archives/legacy/entities?limit=100")
        assert status == 200, entities
        media = [e for e in entities.get("entities", []) if e.get("kind") == "hellen.media.photo"]
        assert len(media) == 1, media
        entity = media[0]
        entity_id = entity["id"]
        rev = entity["rev"]
        STATE["update"] = {
            "id": entity_id,
            "expected_rev": rev,
            "status": "curated",
            "category": "Nature",
            "subcategory": "Plants",
            "tags": ["unsorted-resolved", "agent"],
            "description": "classified by agent smoke",
        }
        approved_message(sid, "classify media")
        status, entities2 = req("/api/v1/archives/legacy/entities?limit=100")
        assert status == 200, entities2
        media2 = [e for e in entities2.get("entities", []) if e.get("id") == entity_id]
        assert len(media2) == 1
        facets = media2[0].get("facets", {})

        def facet_value(name: str) -> object:
            values = facets.get("hellen.media." + name, [])
            if isinstance(values, list) and values and isinstance(values[0], dict):
                return values[0].get("value")
            return None

        assert facet_value("status") == "curated", facets
        assert facet_value("category") == "Nature", facets
        assert media2[0]["rev"] > rev, (media2[0]["rev"], rev)
        print(
            json.dumps(
                {
                    "ok": True,
                    "entity_id": entity_id,
                    "status": facet_value("status"),
                    "category": facet_value("category"),
                    "rev": media2[0]["rev"],
                }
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
