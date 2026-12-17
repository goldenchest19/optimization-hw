#!/bin/sh
set -eu
[ "$(uname -s)" = Linux ] || { echo "Запустите приложение в Linux." >&2; exit 2; }
case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) echo "Для этой архитектуры сборки нет." >&2; exit 2 ;;
esac
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$here/bin/archive-linux-$arch" --config "$here/config.json" "$@"
