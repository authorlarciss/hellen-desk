#!/usr/bin/env python3
"""Packaged PTY tool-path smoke via fake OpenAI-compatible model.

This intentionally exercises the product path:
  user message -> model tool_call(shell.job_start) -> approval ->
  shell job (PTY helper) -> HTTP resize/termios/input/eof -> output.

HTTP shell-job start is NOT implemented and this test does not imply it exists:
the job is started only through the approved tool call. Adding an HTTP start
endpoint is a separate product/security decision.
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
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = Path(os.environ.get("HELLEN_RUNTIME_DIST", ROOT / "runtime-dist" / "hellen-runtime"))


class ModelHandler(BaseHTTPRequestHandler):
    calls = 0

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        ModelHandler.calls += 1
        messages = body.get("messages", [])
        has_tool = any(isinstance(m, dict) and m.get("role") == "tool" for m in messages)
        if not has_tool:
            args = {
                "command": "cat",
                "interactive_stdin": True,
                "pty": True,
                "pty_rows": 24,
                "pty_cols": 80,
                "timeout_s": 10,
            }
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-pty-1",
                        "type": "function",
                        "function": {"name": "shell.job_start", "arguments": json.dumps(args)},
                    }
                ],
            }
        else:
            message = {"role": "assistant", "content": "pty job started"}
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
    server = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    tmp = Path(tempfile.mkdtemp(prefix="hellen-pty-tool-e2e-"))
    work = tmp / "work"
    work.mkdir()
    env = dict(
        os.environ,
        HELLEN_MODEL_URL=f"http://127.0.0.1:{port}/v1/chat/completions",
        HELLEN_MODEL_MODEL="test-model",
        PYTHONUNBUFFERED="1",
    )
    child = subprocess.Popen(
        [
            str(RUNTIME),
            "--data-dir",
            str(tmp / "data"),
            "--shell-sandbox",
            "bwrap",
            "--shell-root",
            str(work),
        ],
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

        status, capabilities = req("/api/v1/capabilities")
        assert status == 200, capabilities
        model_key = capabilities["models"][0]["key"]
        status, role = req(
            "/api/v1/roles",
            {
                "id": "role-pty",
                "model": model_key,
                "tools": ["shell.jobs"],
                "persona": "pty packaged smoke",
            },
            "POST",
        )
        assert status == 201, role
        status, session = req("/api/v1/sessions", {"role": "role-pty", "cwd": str(work)}, "POST")
        assert status == 201, session
        sid = session["id"]
        status, approval_required = req(
            f"/api/v1/sessions/{sid}/messages", {"text": "start PTY cat job"}, "POST"
        )
        assert status == 409 and approval_required.get("code") == "approval_required", approval_required
        approval_id = approval_required["approval_id"]
        status, _ = req(f"/api/v1/approvals/{approval_id}/approve", {}, "POST")
        assert status == 200
        status, sent = req(
            f"/api/v1/sessions/{sid}/messages",
            {"text": "start PTY cat job", "approval_id": approval_id},
            "POST",
        )
        assert status == 200, sent

        job = None
        for _ in range(100):
            status, listed = req(f"/api/v1/sessions/{sid}/shell-jobs")
            assert status == 200, listed
            jobs = listed.get("jobs", [])
            if jobs:
                job = jobs[0]
                break
            time.sleep(0.05)
        assert job is not None, "shell job was not created"
        job_id = job["id"]
        assert job["pty_backend"] == "helper", job
        assert job["pty"] is True and job["has_stdin"] is True and job["stdin_open"] is True, job

        status, resized = req(
            f"/api/v1/sessions/{sid}/shell-jobs/{job_id}/resize",
            {"rows": 40, "cols": 120},
            "POST",
        )
        assert status == 200 and resized.get("pty_rows") == 40 and resized.get("pty_cols") == 120, resized
        status, termios = req(
            f"/api/v1/sessions/{sid}/shell-jobs/{job_id}/termios",
            {"raw": False, "echo": True},
            "POST",
        )
        assert status == 200, termios

        status, _ = req(
            f"/api/v1/sessions/{sid}/shell-jobs/{job_id}/input",
            {"data": "hello pty\n"},
            "POST",
        )
        assert status == 200
        status, _ = req(
            f"/api/v1/sessions/{sid}/shell-jobs/{job_id}/input",
            {"eof": True},
            "POST",
        )
        assert status == 200

        output = ""
        final = job
        for _ in range(100):
            status, final = req(f"/api/v1/sessions/{sid}/shell-jobs/{job_id}")
            assert status == 200, final
            if final.get("status") in {"completed", "failed", "timeout", "killed"}:
                status, out = req(f"/api/v1/sessions/{sid}/shell-jobs/{job_id}/output")
                assert status == 200, out
                output = str(out.get("stdout", ""))
                break
            time.sleep(0.05)
        assert final.get("status") == "completed", final
        assert final.get("pty_backend") == "helper", final
        assert "hello pty" in output, output
        print(
            json.dumps(
                {
                    "ok": True,
                    "job_id": job_id,
                    "status": final["status"],
                    "pty_backend": final["pty_backend"],
                    "pty_rows": final.get("pty_rows"),
                    "pty_cols": final.get("pty_cols"),
                    "output": output,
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
