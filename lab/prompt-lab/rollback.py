#!/usr/bin/env python3
"""Откат системного промпта Helix к сохранённому снимку.

  python lab/prompt-lab/rollback.py --list
  python lab/prompt-lab/rollback.py --to v0-baseline
  python lab/prompt-lab/rollback.py --to v0-baseline --no-restart
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parent
ROOT = LAB.parent.parent
VERSIONS = LAB / "versions"
TARGET = ROOT / "handlers" / "ai_chat.py"


def snapshots() -> list[Path]:
    return sorted(p for p in VERSIONS.glob("*") if (p / "ai_chat.py").exists())


def show_list() -> int:
    items = snapshots()
    if not items:
        print("снимков нет")
        return 1
    print("доступные версии:\n")
    for path in items:
        meta = {}
        if (path / "meta.json").exists():
            meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
        print(f"  {meta.get('version', path.name)}")
        print(f"    папка:   {path.name}")
        print(f"    снят:    {meta.get('saved_at', '?')}")
        print(f"    промпт:  {meta.get('prompt_chars', '?')} символов")
        print(f"    заметка: {meta.get('note', '')}\n")
    return 0


def restore(name: str, restart: bool) -> int:
    matches = [p for p in snapshots() if name in p.name or name == json.loads(
        (p / "meta.json").read_text(encoding="utf-8")).get("version", "") if (p / "meta.json").exists()]
    if not matches:
        print(f"версия «{name}» не найдена. Смотри --list")
        return 1
    source = matches[0]

    shutil.copy2(TARGET, LAB / "ai_chat.py.before-rollback")
    shutil.copy2(source / "ai_chat.py", TARGET)

    check = subprocess.run(
        [str(ROOT / ".venv" / "bin" / "python"), "-c", f"import ast;ast.parse(open(r'{TARGET}').read())"],
        capture_output=True,
    )
    if check.returncode != 0:
        shutil.copy2(LAB / "ai_chat.py.before-rollback", TARGET)
        print("откат отменён: файл не прошёл проверку синтаксиса")
        print(check.stderr.decode()[:400])
        return 1

    print(f"промпт откачен к {source.name}")
    print(f"предыдущая версия сохранена в {LAB / 'ai_chat.py.before-rollback'}")

    if restart:
        subprocess.run(["bash", "run/full_restart.sh"], cwd=str(ROOT))
        print("бот перезапущен")
    else:
        print("перезапуск пропущен (--no-restart): применится при следующем рестарте")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="откат системного промпта")
    parser.add_argument("--list", action="store_true", help="показать версии")
    parser.add_argument("--to", help="имя версии для отката")
    parser.add_argument("--no-restart", action="store_true", help="не перезапускать бота")
    args = parser.parse_args()

    if args.list or not args.to:
        return show_list()
    return restore(args.to, not args.no_restart)


if __name__ == "__main__":
    sys.exit(main())
