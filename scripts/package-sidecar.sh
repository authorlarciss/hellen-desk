#!/usr/bin/env sh
# Собрать (опционально) и скопировать sidecar в ресурсы Electron.
set -eu
cd "$(dirname "$0")/.."

if [ "${1:-}" = "--build" ]; then
    ../hellen-runtime/scripts/build-sidecar.sh
fi

src="${HELLEN_RUNTIME_DIST:-../hellen-runtime/dist/hellen-runtime}"
test -x "$src" || {
    echo "нет $src; сначала ../hellen-runtime/scripts/build-sidecar.sh" >&2
    exit 1
}
mkdir -p runtime-dist
tmp="runtime-dist/hellen-runtime.tmp"
cp "$src" "$tmp"
chmod 755 "$tmp"
mv "$tmp" runtime-dist/hellen-runtime
printf 'packaged %s (%s bytes)\n' "$PWD/runtime-dist/hellen-runtime" "$(wc -c < runtime-dist/hellen-runtime)"
