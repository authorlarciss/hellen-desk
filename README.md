# hellen-desk

Настольное приложение Hellen. Продукт, не пакет ядра.

- Electron shell: окно, меню,жизненный цикл sidecar.
- Python sidecar `hellen-runtime` поднимает агент, Агору и UI на loopback.
- Пользователь не видит порты, токены и три терминала.
- Данные — в профиле пользователя, не в репозитории.

## Dev

```bash
cd ../hellen-runtime
uv venv .venv
uv sync --extra dev

cd ../hellen-desk
npm install
npm start
```

`main.js` сам найдёт `../hellen-runtime/.venv/bin/python`; иначе задай
`HELLEN_RUNTIME_BIN`.

## Packaging

1. Собрать sidecar в `runtime-dist/hellen-runtime` (PyInstaller/Nuitka,
   позже).
2. `npm run dist` — AppImage (Linux), dmg/nsis.

Пока это каркас MVP: установщик, keychain, автообновление и трей — следующие
шаги. См. `hellen-docs/UX.md`, `RUNTIME.md`, ADR-0003.
