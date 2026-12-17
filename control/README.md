# Helix Control

Пульт управления ботом. Три оболочки над одним API:

| Файл | Для чего |
| --- | --- |
| `/control` на хосте | веб-пульт, работает в любом браузере, ставится на телефон как приложение |
| `control/desktop.py` | ПК-версия на tkinter, собирается в `HelixControl.exe` |
| `control/android/` | Android-оболочка (WebView) вокруг того же `/control`, собирается в APK |

## Подключение

1. На хосте в `.env` должен быть `CONTROL_TOKEN` (уже добавлен).
2. Открыть `<адрес хоста>/control`, ввести этот токен.
3. Токен запоминается в браузере или в `~/.helix_control.json` у ПК-версии.

## Сборка

- Windows: `control\build_exe.bat` → `dist\HelixControl.exe`
- Android: `gradle -p control/android assembleDebug` → `control/android/app/build/outputs/apk/debug/app-debug.apk`
- Обе версии сразу: workflow `build-apps` в GitHub Actions, файлы попадают в Releases.

## Что умеет

- Старт, стоп, рестарт бота. Пульт при этом остаётся на связи: стоп гасит
  только `bot.py` и ставит флаг `run/BOT_OFF`, который супервизор уважает.
- Автовключение после падения: снятый `run/BOT_OFF` — бот поднимается сам.
- Статус пяти процессов, время последнего апдейта Telegram, ошибки в логе.
- CPU, RAM, диск, температура, нагрузка, память процесса бота, аптайм хоста.
- Хвост лога.
- Уведомление, когда сервис упал и когда поднялся.
