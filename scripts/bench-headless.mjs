#!/usr/bin/env node
// Reproducible headless performance baseline for packaged sidecar.
import { spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const runtime = process.env.HELLEN_RUNTIME_DIST || path.join(root, "runtime-dist", "hellen-runtime");
if (!existsSync(runtime)) {
  console.error(`missing runtime: ${runtime}`);
  process.exit(2);
}
const now = () => performance.now();
const elapsed = (start) => Math.round((performance.now() - start) * 100) / 100;
const dataDir = await mkdtemp(path.join(tmpdir(), "hellen-bench-"));
const child = spawn(runtime, ["--data-dir", dataDir], {
  stdio: ["ignore", "pipe", "pipe"],
  env: { ...process.env, PYTHONUNBUFFERED: "1" },
});
child.stderr.resume();
const t0 = now();
const ready = await new Promise((resolve, reject) => {
  let buffer = "";
  const timer = setTimeout(() => reject(new Error("ready timeout")), 30000);
  child.stdout.setEncoding("utf8");
  child.stdout.on("data", (chunk) => {
    buffer += chunk;
    const i = buffer.indexOf("\n");
    if (i >= 0) {
      clearTimeout(timer);
      try { resolve(JSON.parse(buffer.slice(0, i))); } catch (e) { reject(e); }
    }
  });
  child.on("exit", (code) => { clearTimeout(timer); reject(new Error(`exit ${code}`)); });
});
const readyMs = elapsed(t0);
const headers = { Authorization: `Bearer ${ready.token}`, "X-Hellen-Api": "1", "Content-Type": "application/json" };
const api = ready.api_url;
const times = {};
let t = now();
let res = await fetch(`${api}/health`); await res.json(); times.healthMs = elapsed(t);
t = now(); res = await fetch(`${api}/api/v1/capabilities`, { headers }); await res.json(); times.capabilitiesMs = elapsed(t);
t = now(); res = await fetch(`${api}/api/v1/sessions`, { method: "POST", headers, body: JSON.stringify({ role: "role-assistant", cwd: dataDir }) }); const session = await res.json(); times.sessionCreateMs = elapsed(t);
const sid = session.id;
t = now(); res = await fetch(`${api}/api/v1/sessions/${sid}/messages`, { method: "POST", headers, body: JSON.stringify({ text: "hello bench" }) }); await res.json(); times.firstMessageMs = elapsed(t);
const rounds = 5;
const starts = [];
for (let i = 0; i < rounds; i += 1) {
  const s = now();
  res = await fetch(`${api}/api/v1/sessions/${sid}/messages`, { method: "POST", headers, body: JSON.stringify({ text: `bench ${i}` }) });
  if (!res.ok) throw new Error(`message ${i} status ${res.status}`);
  await res.json();
  starts.push(elapsed(s));
}
times.messageAvgMs = Math.round((starts.reduce((a, b) => a + b, 0) / starts.length) * 100) / 100;
t = now(); res = await fetch(`${api}/api/v1/sessions/${sid}/history`, { headers }); await res.json(); times.historyMs = elapsed(t);
console.log(JSON.stringify({ readyMs, ...times, sessions: 1, messages: rounds + 1 }, null, 2));
child.kill("SIGTERM");
await new Promise((resolve) => child.once("exit", resolve));
await rm(dataDir, { recursive: true, force: true });
