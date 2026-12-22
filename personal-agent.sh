#!/bin/sh
set -eu
cd "$(dirname "$0")"
file=$(kdialog --title "glyftix · Выберите файл подключения" --getopenfilename "$HOME" "*.device.json")
[ -n "$file" ] && exec python3 -m glyftix.personal agent --config "$file"
