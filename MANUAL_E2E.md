# Hellen desk 0.4.43 — ручной E2E checklist

Проверять на чистом профиле данных:

```bash
export HELLEN_RUNTIME_DATA_DIR="$(mktemp -d /tmp/hellen-e2e-XXXXXX)"
cd hellen-desk
npm start
```

Для модели с HTTP-провайдером добавь env до запуска (или настрой через UI
`Model settings` и перезапусти приложение):

```bash
export HELLEN_MODEL_URL="http://127.0.0.1:8080/v1/chat/completions"
export HELLEN_MODEL_MODEL="your-model"
export HELLEN_MODEL_API_KEY="..."        # не выводится в UI
# optional:
export HELLEN_IMAGE_URL="http://127.0.0.1:8081/v1/image"
```

Если проверяешь собранный sidecar, перед запуском:
`scripts/package-sidecar.sh --build`.

## 1. Запуск и ready/UI

- [ ] `npm start` открывает окно Hellen (или `npm run smoke` проходит без display).
- [ ] Shell не показывает порт/токен; окно загружает UI runtime.
- [ ] `curl -s "$api_url/health"` → `{"status":"ok"}` (при необходимости
      возьми `api_url` из ready JSON в логе sidecar).
- [ ] `curl -s -H "Authorization: Bearer <token>" -H "X-Hellen-Api: 1" "$api_url/api/v1/capabilities"` → 200.
- [ ] UI root отдаёт three-mode shell: режимы `agent` (чат), `archive`, `editor` и настройки.
- [ ] Правая панель «Параметры» показывает «Разговор» и read-only «Профиль сессии»:
      инструменты, возможности, лимит контекста, глубина субагентов,
      область workspace, архитектура; badge `effective` или `legacy fallback`.
- [ ] Для модели в панели видны `Vision` и `Tools модели` из capabilities;
      для старой сессии без profile показывается fallback по роли, а не пустота.

## 2. Model/env и model settings

- [ ] В режиме «Настройки» в `Model settings` виден статус: `configured`, `model`, `provider`,
      `url_configured`, `api_key_set`, `saved`, `applied`, `restart_required`.
- [ ] Поле API key пустое; при `api_key_set=true` есть placeholder; можно
      отметить «Очистить API key».
- [ ] Сохранить изменения модели → показан `restart_required`, статус
      обновился; перезапустить приложение → настройки применились.
- [ ] Проверить 403/400: неверный URL/пустой model или токен без прав
      показывают понятную ошибку в панели.

## 3. Роли

- [ ] В режиме «Настройки» открыть редактор ролей: список ролей, выбор, форма RoleSpec
      (`id/model/tools/max_depth/interrupt/budgets/persona/cwd/role_version/extends`).
- [ ] Создать роль (`POST /api/v1/roles`), затем изменить (`PUT`).
- [ ] После сохранения dropdown `Роль` обновился; новая роль доступна для сессии.
- [ ] Некорректное поле/403 отображаются в форме.

## 4. Сессия и текст

- [ ] Создать сессию с ролью и cwd; сессия появилась в списке.
- [ ] Отправить текст; в чате появляется user-turn и streaming-ответ agent.
- [ ] В streaming видны `delta`, `done`, frame/usage; при tool-loop —
      `message.tool_call` и `message.tool_result`.
- [ ] История после перезагрузки содержит оба сообщения.

## 5. Image upload и tool image

- [ ] Прикрепить PNG/JPEG через file input: превью появляется, запрос уходит
      в `POST /api/v1/blobs` (base64), blob доступен по `/api/v1/blobs/{sha}`.
- [ ] Отправить сообщение с вложением: в user-сообщении и истории видно
      thumbnail, а не base64 inline.
- [ ] Если модель/инструмент возвращает `blob_ref`/`sha256+image/*`/`uri blob://`,
      в tool result (stream и history tool steps) виден thumbnail через
      `/api/v1/blobs/{sha}`.
- [ ] После отправки composer очищен от вложений.
- [ ] Ошибки: файл >10 МБ, не-image, 400/413 показывают сообщение.

## 6. Approval

- [ ] Спровоцировать approval (создание сессии/роль или tool, требующий
      approval).
- [ ] В баннере видны `tool_name`, `tool_call_id`, `input_hash`, session/role/cwd.
- [ ] После approve/deny видны `status`, `decided_by`, `reason`; кнопка approve
      скрыта; история/линия обновилась.
- [ ] `approval.created` с кратким SSE payload догружает metadata через
      `GET /api/v1/approvals/{id}` (или список).

## 7. Stream/SSE

- [ ] SSE `/api/v1/events` обновляет сессии/агентов/approvals без ручного reload.
- [ ] При обрыве/ошибке stream показывается ошибка, UI остаётся рабочим.
- [ ] `node --check hellen_ui/static/*.js` и `npm run smoke` проходят.

## 8. Restart persistence

- [ ] Выйти через трей «Выход» (не просто закрыть окно).
- [ ] Запустить снова с тем же `HELLEN_RUNTIME_DATA_DIR`.
- [ ] Сохранились: сессии, сообщения/история, роли, модель-настройки,
      загруженные изображения и tool steps.
- [ ] После restart `restart_required` сбрасывается/настройки applied
      согласно ответу runtime.

## 9. Release sanity

- [ ] `scripts/package-sidecar.sh --build` собирает `runtime-dist/hellen-runtime`.
- [ ] `npm run smoke` проходит на собранном sidecar.
- [ ] `npm run dist` собирает AppImage `dist/Hellen-0.4.43.AppImage`
      (при read-only HOME: `ELECTRON_BUILDER_CACHE=$PWD/.electron-builder-cache
      ELECTRON_CACHE=$PWD/.electron-cache npm run dist`).
- [ ] Sidecar внутри `dist/linux-unpacked/resources/runtime/hellen-runtime`
      совпадает по sha256 с `runtime-dist/hellen-runtime`.
- [ ] `git status` не содержит `dist/` и `runtime-dist/` (они gitignored).
