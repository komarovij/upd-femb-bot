#!/bin/sh
# Страница со скриншотами: собирает и отдаёт на 12001 (корень — tools/).
set -e
cd "$(dirname "$0")/../.."
python3 tools/shots-site/build.py
exec python3 -m http.server 12001 --directory tools --bind 0.0.0.0
