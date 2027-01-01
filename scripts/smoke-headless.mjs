#!/usr/bin/env node
// Headless smoke: sidecar с temp data dir → ready JSON → health/capabilities/UI root.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const timeoutMs = Number(process.env.HELLEN_SMOKE_TIMEOUT_MS || 30000);

function isPythonExecutable(command) {
  return /(^|[\\/])python(?:[0-9.]*)?(?:\.exe)?$/.test(path.basename(command));
}

function resolveRuntime() {
  if (process.env.HELLEN_RUNTIME_BIN) {
    const command = process.env.HELLEN_RUNTIME_BIN;
    return {
      command,
      args: isPythonExecutable(command) ? ["-m", "hellen_runtime"] : [],
    };
  }
  const packaged =
    process.env.HELLEN_RUNTIME_DIST || path.join(root, "runtime-dist", "hellen-runtime");
  if (existsSync(packaged)) {
    return { command: packaged, args: [] };
  }
  const python = path.join(root, "..", "hellen-runtime", ".venv", "bin", "python");
  if (existsSync(python)) {
    return { command: python, args: ["-m", "hellen_runtime"] };
  }
  throw new Error(
    "sidecar не найден: собери runtime-dist/hellen-runtime или задай HELLEN_RUNTIME_BIN",
  );
}

function waitForReady(child, stderrTail) {
  return new Promise((resolve, reject) => {
    let buffer = "";
    let settled = false;
    const finish = (fn, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.stdout.off("data", onData);
      child.off("exit", onExit);
      child.off("error", onError);
      fn(value);
    };
    const onData = (chunk) => {
      buffer += chunk;
      let index = buffer.indexOf("\n");
      while (index >= 0) {
        const line = buffer.slice(0, index).trim();
        buffer = buffer.slice(index + 1);
        if (line) {
          try {
            const ready = JSON.parse(line);
            if (
              ready &&
              typeof ready === "object" &&
              typeof ready.url === "string" &&
              typeof ready.token === "string" &&
              ready.token &&
              typeof ready.api_url === "string" &&
              ready.api_url
            ) {
              finish(resolve, ready);
              return;
            }
          } catch {
            // non-JSON sidecar log line
          }
        }
        index = buffer.indexOf("\n");
      }
    };
    const onExit = (code, signal) => {
      finish(
        reject,
        new Error(
          `sidecar завершился до ready (code=${code}, signal=${signal}): ${stderrTail()}`,
        ),
      );
    };
    const onError = (error) => finish(reject, error);
    const timer = setTimeout(() => {
      finish(reject, new Error(`ready JSON не получен за ${timeoutMs} ms`));
    }, timeoutMs);
    child.stdout.setEncoding("utf8");
    child.stdout.on("data", onData);
    child.on("exit", onExit);
    child.on("error", onError);
  });
}

async function waitExit(child, ms = 5000) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  await new Promise((resolve) => {
    const timer = setTimeout(() => {
      child.kill("SIGKILL");
    }, ms);
    child.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
  });
}

async function main() {
  const runtime = resolveRuntime();
  const dataDir = await mkdtemp(path.join(tmpdir(), "hellen-desk-smoke-"));
  let stderr = "";
  const child = spawn(runtime.command, [...runtime.args, "--data-dir", dataDir], {
    stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env, PYTHONUNBUFFERED: "1" },
  });
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (chunk) => {
    stderr += chunk;
    if (stderr.length > 4000) stderr = stderr.slice(-4000);
  });
  try {
    const ready = await waitForReady(child, () => stderr.trim());
    assert.match(ready.url, /^http:\/\/(127\.0\.0\.1|localhost):\d+\//);
    assert.match(ready.api_url, /^http:\/\/(127\.0\.0\.1|localhost):\d+$/);
    assert.ok(ready.token.length > 0, "ready.token must be non-empty");
    assert.equal(path.resolve(ready.data_dir), path.resolve(dataDir));

    const healthResponse = await fetch(`${ready.api_url}/health`);
    assert.equal(healthResponse.status, 200, "runtime /health status");
    const health = await healthResponse.json();
    assert.equal(health.status, "ok", "runtime /health payload");

    const capabilitiesResponse = await fetch(`${ready.api_url}/api/v1/capabilities`, {
      headers: {
        Authorization: `Bearer ${ready.token}`,
        "X-Hellen-Api": "1",
      },
    });
    assert.equal(capabilitiesResponse.status, 200, "capabilities status");
    const capabilities = await capabilitiesResponse.json();
    assert.ok(Array.isArray(capabilities.capabilities), "capabilities list");
    assert.equal(capabilities.api_version, "1");

    const uiResponse = await fetch(ready.url);
    assert.equal(uiResponse.status, 200, "UI root status");
    const uiHtml = await uiResponse.text();
    assert.match(uiHtml, /Hellen/);
    assert.match(uiHtml, /archive-panel/);
    assert.match(uiHtml, /agent-panel/);
    assert.match(uiHtml, /chat-screen/);
    assert.match(uiHtml, /settings-screen/);

    const uiHealth = await fetch(new URL("health", ready.url));
    assert.equal(uiHealth.status, 200, "UI /health status");

    const apiHeaders = {
      Authorization: `Bearer ${ready.token}`,
      "X-Hellen-Api": "1",
      "Content-Type": "application/json",
    };
    const sessionResponse = await fetch(`${ready.api_url}/api/v1/sessions`, {
      method: "POST",
      headers: apiHeaders,
      body: JSON.stringify({ role: "role-assistant", cwd: dataDir }),
    });
    assert.ok([200, 201].includes(sessionResponse.status), "session create status");
    const session = await sessionResponse.json();
    assert.ok(typeof session.id === "string" && session.id.length > 0, "session id");
    const messageResponse = await fetch(
      `${ready.api_url}/api/v1/sessions/${session.id}/messages`,
      {
        method: "POST",
        headers: apiHeaders,
        body: JSON.stringify({ text: "hello headless" }),
      },
    );
    assert.equal(messageResponse.status, 200, "agent message status");
    const sent = await messageResponse.json();
    assert.equal(sent.agent_turn?.text, "echo: hello headless", "agent reply");
    const historyResponse = await fetch(
      `${ready.api_url}/api/v1/sessions/${session.id}/history`,
      { headers: apiHeaders },
    );
    assert.equal(historyResponse.status, 200, "session history status");
    const history = await historyResponse.json();
    assert.ok(Array.isArray(history.turns) && history.turns.length >= 2, "session history turns");

    console.log(
      `smoke ok: api=${ready.api_url} ui=${ready.url} ` +
        `capabilities=${capabilities.capabilities.length} data_dir=${ready.data_dir}`,
    );
  } finally {
    child.kill("SIGTERM");
    await waitExit(child);
    await rm(dataDir, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(`smoke failed: ${error?.stack || error}`);
  process.exitCode = 1;
});
