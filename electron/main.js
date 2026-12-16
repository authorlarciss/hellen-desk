"use strict";


const { app, BrowserWindow, Menu, Tray, dialog, nativeImage, shell } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

let window = null;
let runtime = null;
let runtimeInfo = null;
let tray = null;
let stopping = false;
let quitting = false;

function dataDirArgs() {
  const dir = process.env.HELLEN_RUNTIME_DATA_DIR;
  return dir ? ["--data-dir", dir] : [];
}

function isPythonExecutable(command) {
  return /(^|[\\/])python(?:[0-9.]*)?(?:\.exe)?$/.test(path.basename(command));
}

function runtimeCommand() {
  const extra = dataDirArgs();
  if (app.isPackaged) {
    const binary = process.platform === "win32" ? "hellen-runtime.exe" : "hellen-runtime";
    return {
      command: path.join(process.resourcesPath, "runtime", binary),
      args: extra,
    };
  }
  if (process.env.HELLEN_RUNTIME_BIN) {
    const command = process.env.HELLEN_RUNTIME_BIN;
    return {
      command,
      args: isPythonExecutable(command) ? ["-m", "hellen_runtime", ...extra] : extra,
    };
  }
  const dev = path.resolve(__dirname, "..", "..", "hellen-runtime", ".venv", "bin", "python");
  if (fs.existsSync(dev)) {
    return { command: dev, args: ["-m", "hellen_runtime", ...extra] };
  }
  return {
    command: process.platform === "win32" ? "python" : "python3",
    args: ["-m", "hellen_runtime", ...extra],
  };
}

function isLoopbackRuntimeUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== "http:") return false;
    if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") return false;
    return Boolean(url.port);
  } catch {
    return false;
  }
}

function handleReadyLine(line) {
  let ready;
  try {
    ready = JSON.parse(line);
  } catch {
    return false;
  }
  if (!ready || typeof ready !== "object") return false;
  const url = typeof ready.url === "string" ? ready.url : "";
  const token = typeof ready.token === "string" ? ready.token.trim() : "";
  if (!isLoopbackRuntimeUrl(url) || !token) return false;
  if (
    typeof ready.api_url === "string" &&
    ready.api_url &&
    !isLoopbackRuntimeUrl(ready.api_url)
  ) {
    return false;
  }
  runtimeInfo = { ...ready, url, token };
  if (window && !window.isDestroyed()) window.loadURL(url);
  return true;
}

function loadingPage(message) {
  const safe = String(message).replaceAll("&", "&amp;").replaceAll("<", "&lt;");
  return encodeURIComponent(`<!doctype html>
<html><head><meta charset="utf-8"><title>Hellen</title>
<style>
  html,body{height:100%;margin:0;background:#111;color:#eee;font:15px system-ui}
  main{height:100%;display:grid;place-items:center;text-align:center;gap:8px}
  .muted{color:#888}
</style></head>
<body><main><h1>Hellen</h1><p>${safe}</p><p class="muted">локальный рантайм запускается</p></main></body></html>`);
}

function show(message) {
  if (!window || window.isDestroyed()) return;
  window.loadURL(`data:text/html;charset=utf-8,${loadingPage(message)}`);
}

function startRuntime() {
  const spec = runtimeCommand();
  runtime = spawn(spec.command, spec.args, {
    stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env, PYTHONUNBUFFERED: "1" },
  });

  let buffer = "";
  runtime.stdout.setEncoding("utf8");
  runtime.stdout.on("data", (chunk) => {
    buffer += chunk;
    let index = buffer.indexOf("\n");
    while (index >= 0) {
      const line = buffer.slice(0, index).trim();
      buffer = buffer.slice(index + 1);
      if (line && !handleReadyLine(line)) {
        // sidecar may log non-JSON lines; keep stdout for the ready line
      }
      index = buffer.indexOf("\n");
    }
  });

  runtime.stderr.setEncoding("utf8");
  runtime.stderr.on("data", (chunk) => process.stderr.write(chunk));

  runtime.on("error", (error) => {
    show(`Не удалось запустить рантайм: ${error.message}`);
  });
  runtime.on("exit", (code) => {
    runtime = null;
    runtimeInfo = null;
    if (!stopping && code !== 0) {
      dialog.showErrorBox("Hellen", `Рантайм завершился с кодом ${code}.`);
      app.quit();
    }
  });
}

function stopRuntime() {
  stopping = true;
  if (runtime && !runtime.killed) {
    runtime.kill("SIGTERM");
  }
  runtime = null;
  runtimeInfo = null;
}

function stopForSignal() {
  quitting = true;
  stopRuntime();
  if (app.isReady()) app.quit();
  else process.exit(0);
}

process.on("SIGTERM", stopForSignal);
process.on("SIGINT", stopForSignal);

function createWindow() {
  window = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 900,
    minHeight: 600,
    title: "Hellen",
    backgroundColor: "#111111",
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  window.once("ready-to-show", () => window.show());
  window.on("close", (event) => {
    if (quitting) return;
    event.preventDefault();
    window.hide();
  });
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://") || url.startsWith("http://")) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });
  show("Подключаюсь к локальному рантайму");
  startRuntime();
}

function showWindow() {
  if (!window || window.isDestroyed()) return;
  window.show();
  window.focus();
}

function createTray() {
  const iconPath = path.join(__dirname, "..", "assets", "icon.png");
  const icon = nativeImage.createFromPath(iconPath);
  tray = new Tray(icon.resize({ width: 22, height: 22 }));
  tray.setToolTip("Hellen");
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: "Открыть Hellen", click: showWindow },
      { type: "separator" },
      {
        label: "Выход",
        click: () => {
          quitting = true;
          app.quit();
        },
      },
    ]),
  );
  tray.on("click", showWindow);
}

function buildMenu() {
  const template = [
    {
      label: "Hellen",
      submenu: [
        { role: "about" },
        { type: "separator" },
        { role: "quit" },
      ],
    },
    {
      label: "Вид",
      submenu: [
        { role: "reload" },
        { role: "toggleDevTools" },
        { type: "separator" },
        { role: "resetZoom" },
        { role: "zoomIn" },
        { role: "zoomOut" },
        { type: "separator" },
        { role: "togglefullscreen" },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

app.whenReady().then(() => {
  app.setAppUserModelId("dev.hellen.desk");
  buildMenu();
  createWindow();
  createTray();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("before-quit", () => {
  quitting = true;
  stopRuntime();
});
app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
