#!/usr/bin/env bash
# Крутит стенд порциями, пока не упрётся в общий потолок вызовов.
set -u
cd "$(dirname "$0")/../.." || exit 1
SLEEP=${LAB_SLEEP:-600}
while true; do
  [ -f lab/prompt-lab/STOP ] && { echo "стоп-кран: выходим"; break; }
  .venv/bin/python lab/prompt-lab/lab.py --run --max-calls 12 || break
  .venv/bin/python lab/prompt-lab/lab.py --report >/dev/null
  sleep "$SLEEP"
done
