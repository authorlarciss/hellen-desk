# Hellen desk 0.4.68 — ручной E2E checklist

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
- [ ] `npm run dist` собирает AppImage `dist/Hellen-0.4.68.AppImage`
      (при read-only HOME: `ELECTRON_BUILDER_CACHE=$PWD/.electron-builder-cache
      ELECTRON_CACHE=$PWD/.electron-cache npm run dist`).
- [ ] Sidecar внутри `dist/linux-unpacked/resources/runtime/hellen-runtime`
      совпадает по sha256 с `runtime-dist/hellen-runtime`.
- [ ] `git status` не содержит `dist/` и `runtime-dist/` (они gitignored).


## 10. Archive catalog и объекты

- [ ] Archive mode показывает каталог карточек: title/type/status/owner/tags/favorite/object_count/storage_bytes/updated_at.
- [ ] Фильтры owner/status/favorite/title, сортировка и pagination работают; счётчик total корректен.
- [ ] Выбор карточки → объекты выбранного архива (`/archives/{id}/entities`), scope-pill `архив: <id>`.
- [ ] Снятие выбора возвращает обычный список `/api/v1/entities`.
- [ ] `include deleted` показывает tombstones; active entity можно Delete, deleted — Restore.
- [ ] Delete с входящими ссылками показывает `409 reference_in_use`; после удаления ссылки purge доступен только для tombstone.
- [ ] Stats → «Пересчитать stats» обновляет object_count/storage_bytes; `archive_empty` показывается сообщением.
- [ ] Export скачивает `{archive_id}.hellen-archive.json`; Import с target создаёт карточку и выбирает импортированный архив.
- [ ] Graph block показывает parents/children, canonical refs, клик открывает entity (включая cross-archive).

## 11. Editor workspace

- [ ] Editor mode показывает сессию, file list, навигацию по папкам и symlink `readable=false`.
- [ ] Открытие UTF-8 файла показывает content/path/size/sha256; binary/oversize дают 415/413.
- [ ] Редактирование включает dirty/unsaved; Save (Ctrl/Cmd+S) отправляет `expected_sha256` и сбрасывает dirty.
- [ ] Конфликт `409 sha256_conflict` показывает сообщение и перечитывает файл с диска.
- [ ] New file создаёт пустой файл, открывает его и сохраняет content.
- [ ] Rename file/dir работает; Delete file работает; 409 `destination_exists` показывается.

## 12. Notes/private memory

- [ ] Notes panel показывает shared/participant notes; owner filter и active_only работают.
- [ ] Create/edit/revise note; SSE `session.note.*` обновляет список.
- [ ] Private notes другого participant не видны; `owner=participant:<id>` требует active agent.

## 13. Текущие ограничения ручной проверки

- Browser automation: 17 Firefox E2E через geckodriver (Firefox 160 + geckodriver 0.37.1); real download не проверяется.
- Vector index live write-through: после добавления embeddings нужен `POST /api/v1/vector-index/rebuild` или restart.
- Multi-agent parallel per-participant leases, Landlock, MCP HTTP/2, desktop macOS/Windows, shell PTY/stdin — ещё не реализованы.


## 14. Text/vector/hybrid search и embeddings

- [ ] `text_index_path` задан (`HELLEN_TEXT_INDEX_PATH`) и после `POST /api/v1/text-index/rebuild` поиск `POST /api/v1/archives/{id}/search/text` возвращает BM25 hits.
- [ ] Trigram mode находит substring/кириллицу; snippet содержит `<mark>`.
- [ ] Tombstoned entity не возвращается из text search даже при stale index entry; dedup один hit на entity.
- [ ] `vector_index_path` задан; `POST .../entities/{id}/embed` создаёт embedding, `indexed=true`; `/similar` (vector/entity) работает без rebuild.
- [ ] HTTP/local embedding provider настроен через env; `/embed` использует его; api_key не появляется в capabilities/ready/логах.
- [ ] `POST /api/v1/archives/{id}/search/hybrid` с text query и vector/entity возвращает `sources=["text","vector"]` и RRF score.
- [ ] Disabled text/vector index дают понятный 409; tombtones не попадают в hybrid.
- [ ] `vector_index` rebuild и `text_index` rebuild обновляют metadata/capabilities.

## 15. Текущие ограничения поиска/embeddings

- Hash provider — детерминированный non-semantic fallback, не для качества.
- Real local `sentence_transformers` provider требует установленного optional пакета/весов; в текущем окружении skipped.
- ANN/HNSW ещё не реализован: exact `SqliteVectorIndex` full scan.
- Embeddings и text indexes rebuild/live ограничены: text index требует rebuild; vector index live обновляется при `/embed`, внешние записи — rebuild/restart.
- Hybrid RRF scores — weighted contributions, не raw BM25/cosine.


## 16. Shell jobs: stdin, PTY, metadata

- [ ] `shell.exec` без `pty` работает как раньше; `pty=true` показывает `test -t 1 && echo tty` как tty; без pty — no-tty.
- [ ] `shell.exec` `pty_rows=24`, `pty_cols=80` даёт `stty size` → `24 80`; `pty_raw=true` включает raw termios (проверить `stty -a`: `-icanon`/`-echo`).
- [ ] `shell.job_start` с `interactive_stdin=true` принимает `shell.job_input` (data/eof) и `cat` возвращает отправленный текст; после EOF job completed.
- [ ] HTTP `POST /api/v1/sessions/{id}/shell-jobs/{job_id}/input` с `data`/`eof` работает и не эхает stdin в response.
- [ ] PTY job: `job_start pty=true` + `shell.job_input`; вывод может содержать `\r\n`/эхо; timeout/kill освобождают stdin.
- [ ] При отсутствии util-linux `script` PTY деградирует в non-PTY с warning/metadata `pty_degraded=true`, job не падает.
- [ ] Landlock+PTY: запись в workspace разрешена, вне workspace запрещена; `/dev/null`/`/dev/pts` разрешены только для PTY.

## 17. HNSW backend

- [ ] `HELLEN_HNSW_INDEX_PATH=/path/to/dir` (или `--hnsw-index`) запускает HNSW backend; capabilities/metadata `backend="hnsw"`, `path` directory.
- [ ] `HNSW_M/EF_CONSTRUCTION/EF_SEARCH/EXACT_SCAN_THRESHOLD` меняют metadata/tuning; `hnsw_exact_scan_threshold=0` допустим.
- [ ] `vector_index_path` и `hnsw_index_path` одновременно → fail-fast.
- [ ] `/embed` live upsert и `/vector-index/rebuild` работают с HNSW; `/similar` entity/vector mode находит соседей.
- [ ] HNSW directory сохраняется между restart; при отсутствии `hnswlib` startup fail-fast (в поставке hnswlib/numpy включены).
- [ ] Tuning передаётся при reopen заново — directory metadata tuning не хранит.

## 18. Оставшиеся ограничения

- Нет dynamic PTY resize/termios API (есть только initial rows/cols/raw).
- MCP HTTP/2 не реализован; desktop macOS/Windows providers отсутствуют.
- final manual E2E ещё не проведён пользователем; real sentence_transformers weights/package smoke opt-in.


## 19. PTY control API (0.4.66)

- [ ] PTY job через helper (`pty_backend=helper`): `shell.job_resize`/HTTP `/resize` меняет `stty size` (например 24x80 → 40x120).
- [ ] `shell.job_termios`/HTTP `/termios` с `raw=true`/`echo=false` меняет `stty -a` (`-icanon`, `-echo`); `raw=false` возвращает sane-режим.
- [ ] HTTP resize/termios требуют `sessions.write`, owner/participant isolation, отдают safe payload без stdout/stderr/data.
- [ ] script fallback PTY: resize/termios возвращают 409 `shell_job_pty_control_unavailable` (dynamic control недоступен).
- [ ] raw PTY + EOF: stdin pump останавливается, но процесс может требовать timeout/kill; canonical PTY EOF работает через VEOF.
- [ ] `pty_backend` виден в job payload/capabilities; helper и landlock helper присутствуют в packaged sidecar.
