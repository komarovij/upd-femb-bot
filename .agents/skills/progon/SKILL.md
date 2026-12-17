---
name: progon
description: Поднимает бота и весь пульт после падения. Использовать на слова «прогон», «подними бота», «бот упал», «бот молчит», «проверь сервисы».
triggers:
- прогон
- подними бота
- бот упал
- бот молчит
- проверь сервисы
---

# Прогон: поднять бота и пульт

Порядок строго такой, ничего не выдумывать.

1. Проверить состояние:

```bash
cd /workspace/project && bash run/check.sh; echo "код: $?"
```

2. Если `check.sh` вернул не 0 (кто-то из пяти сервисов лежит) — поднять всю связку:

```bash
cd /workspace/project && setsid nohup bash run/full_restart.sh >/dev/null 2>&1 & sleep 20; bash run/check.sh
```

3. Убедиться, что бот реально опрашивает Telegram, а не просто висит процессом:

```bash
cd /workspace/project && tail -5 run/logs/bot.log
```

В логе должно быть `Run polling for bot @pley_fembot`. Если там `Polling stopped` или трейсбек — смотреть причину:

```bash
cd /workspace/project && tail -40 run/logs/bot.log
```

4. Отдать владельцу короткий отчёт: кто был мёртв, что поднял, текущие pid, ссылка на пульт и ключ:

- панель: https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/control
- ключ: `2ab0764b07f3013ca3fe84610db4f473`

## Чего не делать

- Не запускать `bot.py` вручную в обход супервизора: получится второй поллинг, и Telegram ответит `Conflict`.
- Не трогать `run/DISABLED` и `run/BOT_OFF`, если владелец сам не просил выключить бота.
- Не перезапускать связку «на всякий случай», если `check.sh` вернул 0.
