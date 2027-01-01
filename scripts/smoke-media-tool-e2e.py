#!/usr/bin/env python3
"""Packaged media tool-path smoke via fake OpenAI-compatible model.

Path: message -> approval -> media.import (photo, probe+thumbnail) ->
media.find -> final -> archive entities query. No HTTP media start endpoint;
import runs only through the approved tool.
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
                        "id": "call-media-import",
                        "type": "function",
                        "function": {
                            "name": "media.import",
                            "arguments": json.dumps(
                                {
                                    "path": ".",
                                    "dry_run": False,
                                    "copy_files": True,
                                    "probe": True,
                                    "thumbnails": True,
                                    "deduplicate": True,
                                }
                            ),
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
                        "id": "call-media-find",
                        "type": "function",
                        "function": {
                            "name": "media.find",
                            "arguments": json.dumps({"kind": "photo", "limit": 10}),
                        },
                    }
                ],
            }
        else:
            message = {"role": "assistant", "content": "media imported"}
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
        print("ffmpeg unavailable: skip media smoke", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    tmp = Path(tempfile.mkdtemp(prefix="hellen-media-tool-e2e-"))
    work = tmp / "work"
    work.mkdir()
    photo = work / "sample.png"
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=32x24", "-frames:v", "1", str(photo)],
        check=True,
    )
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
                with urllib.request.urlopen(request, timeout=30) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.loads(error.read().decode() or "{}")

        status, caps = req("/api/v1/capabilities")
        assert status == 200, caps
        model_key = caps["models"][0]["key"]
        status, role = req(
            "/api/v1/roles",
            {
                "id": "role-media",
                "model": model_key,
                "tools": ["archive.write", "archive.read", "workspace.read"],
                "persona": "media packaged smoke",
            },
            "POST",
        )
        assert status == 201, role
        status, session = req("/api/v1/sessions", {"role": "role-media", "cwd": str(work)}, "POST")
        assert status == 201, session
        sid = session["id"]
        status, approval_required = req(
            f"/api/v1/sessions/{sid}/messages", {"text": "import media"}, "POST"
        )
        assert status == 409 and approval_required.get("code") == "approval_required", approval_required
        approval_id = approval_required["approval_id"]
        status, _ = req(f"/api/v1/approvals/{approval_id}/approve", {}, "POST")
        assert status == 200
        status, sent = req(
            f"/api/v1/sessions/{sid}/messages",
            {"text": "import media", "approval_id": approval_id},
            "POST",
        )
        assert status == 200, sent
        status, entities = req("/api/v1/archives/legacy/entities")
        assert status == 200, entities
        items = entities.get("entities", [])
        media = [e for e in items if str(e.get("kind", "")).startswith("hellen.media.")]
        assert len(media) >= 1, items
        def facet_text(entity: dict, name: str) -> str:
            values = entity.get("facets", {}).get("hellen.media." + name, [])
            if isinstance(values, list) and values:
                first = values[0]
                if isinstance(first, dict):
                    return str(first.get("value", ""))
            return ""

        assert any(facet_text(e, "original_filename") == "sample.png" for e in media), media
        status, history = req(f"/api/v1/sessions/{sid}/history")
        assert status == 200, history
        text = json.dumps(history, ensure_ascii=False)
        assert "media.import" in text and "media.find" in text, text[:1000]
        print(
            json.dumps(
                {
                    "ok": True,
                    "media_entities": len(media),
                    "kinds": sorted({e.get("kind") for e in media}),
                    "approval_id": approval_id,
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
