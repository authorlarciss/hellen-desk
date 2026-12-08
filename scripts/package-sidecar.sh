#!/usr/bin/env sh
# Скопировать собранный sidecar в ресурсы Electron.
set -eu
cd "$(dirname "$0")/.."
src="../hellen-runtime/dist/hellen-runtime"
test -x "$src" || { echo "нет $src; сначала scripts/build-sidecar.sh" >&2; exit 1; }
mkdir -p runtime-dist
cp "$src" runtime-dist/hellen-runtime
chmod 755 runtime-dist/hellen-runtime
printf 'packaged %s\n' "$PWD/runtime-dist/hellen-runtime"
