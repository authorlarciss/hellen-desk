# hellen-desk: текущая архитектура

Версия desk: `0.3.0` (UI `0.3.0`).

## Поток запуска

1. Electron `electron/main.js` запускает sidecar `hellen-runtime`:
   - packaged: `resources/runtime/hellen-runtime`;
   - dev: `../hellen-runtime/.venv/bin/python -m hellen_runtime` или
     `HELLEN_RUNTIME_BIN`;
   - `--data-dir` передаётся, если задан `HELLEN_RUNTIME_DATA_DIR`.
2. Sidecar печатает в stdout одну строку ready JSON:
   `url`, `token`, `data_dir`, `api_url`, `instance_id`, `api_version`,
   `capabilities`, `models`, `tools`.
3. Shell принимает ready только если:
   - `url` — loopback `http://127.0.0.1:<port>/` (или `localhost`);
   - `token` — непустая строка;
   - `api_url` (если есть) — loopback HTTP URL.
   Токен не выводится в renderer/URL и остаётся в sidecar/UI proxy;
   окно загружает `ready.url`.
4. `before-quit` отправляет sidecar SIGTERM; sidecar закрывает серверы.

## Sidecar

Один процесс `hellen-runtime` владеет:

- unified API `/api/v1/*` (sessions, agents, roles, approvals,
  model-settings, entities archive, blobs, SSE events);
- UI server: статика `hellen-ui` и same-origin proxy всех `/api/v1/*` в
  unified API с Bearer-токеном и `X-Hellen-Api: 1`;
- archive engine (`hellen-agora` + storage) для `archive.type: agent`;
- harness: agent loop, model/tool plugins, approvals, tool steps;
- persistent model settings и blob store.

UI не имеет отдельного archive backend: `hellen-ui` знает только
`runtime_url`. UI 0.3.0 — three-mode shell (agent/archive/editor/settings):
чат с правой панелью параметров, effective session profile (tools,
capabilities, context_limit, max_depth, workspace_scope, architecture),
model settings, роли, approvals, вложения и tool image previews.

## Данные

Каталог данных: `--data-dir` / `$XDG_DATA_HOME/hellen`
(`~/.local/share/hellen`). Внутри — ledger/archive, model settings, blobs,
история сессий и ролей. Перезапуск sidecar сохраняет состояние.

## Модель и изображения

- Модель: `HELLEN_MODEL_URL`, `HELLEN_MODEL_MODEL`, `HELLEN_MODEL_API_KEY`,
  `HELLEN_MODEL_TIMEOUT`, `HELLEN_MODEL_CONTEXT_WINDOW`,
  `HELLEN_MODEL_MAX_OUTPUT`, `HELLEN_MODEL_TOKENIZER`; либо
  `GET/PUT /api/v1/model-settings` (application — после restart).
- Изображения: `POST /api/v1/blobs` (base64), GET `/api/v1/blobs/{sha}`,
  вложения в `/messages` и `/messages/stream`; tool result с `blob_ref`
  показывается thumbnail через blob URL, без base64 inline.
- Image backend (опционально): `HELLEN_IMAGE_URL`, `HELLEN_IMAGE_API_KEY`,
  `HELLEN_IMAGE_TIMEOUT`.

## Упаковка

- `../hellen-runtime/scripts/build-sidecar.sh` → PyInstaller
  `hellen-runtime/dist/hellen-runtime`.
- `scripts/package-sidecar.sh [--build]` → `runtime-dist/hellen-runtime`
  (gitignored).
- `npm run dist` → AppImage/Linux (dmg/nsis — цели electron-builder);
  при read-only `$HOME/.cache` задать
  `ELECTRON_BUILDER_CACHE=$PWD/.electron-builder-cache`
  `ELECTRON_CACHE=$PWD/.electron-cache`.
- `npm run smoke` → headless проверка sidecar без display.

## Проверки

- `node --check electron/main.js`
- `npm run smoke`
- `MANUAL_E2E.md` — ручной сценарий пользователя.
