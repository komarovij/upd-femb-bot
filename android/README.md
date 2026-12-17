# Helix Control для Android

Обёртка вокруг того же пульта, что открывается по `/control`: одно окно WebView
без адресной строки, тёмный фон, кнопка «назад» листает историю, при обрыве связи
показывает страницу с кнопкой «Повторить». Пакет `dev.helix.control`, minSdk 23
(Android 6 и новее), target 33.

Скачать готовый: `webapp/HelixControl.apk` или из релиза `android-v1`.

## Что внутри

```
android/
├── AndroidManifest.xml
├── build.sh                 сборка без Gradle
├── res/values/styles.xml    тёмная тема
├── res/drawable/icon.png    иконка
└── src/dev/helix/control/MainActivity.java
```

`MainActivity` создаёт WebView, включает JavaScript и DOM storage (в нём живёт
ключ доступа), грузит `https://work-1-ibllcyrulegzsivq.prod-runtime.all-hands.dev/control`.
Ключ в приложение не зашит: он вводится один раз на телефоне и остаётся в
localStorage WebView.

## Сборка

Нужны JDK 17+ и Android SDK с `build-tools;35.0.0` и `platforms;android-34`.
SDK ищется в `$ANDROID_SDK_ROOT`, иначе в `~/android-sdk`.

```bash
# один раз
sdkmanager "platform-tools" "platforms;android-34" "build-tools;35.0.0"

./android/build.sh     # на выходе android/HelixControl.apk
```

Сборка идёт без Gradle: `aapt2` собирает ресурсы и манифест, `javac` компилирует
Java, `d8` делает `classes.dex`, `zipalign` выравнивает, `apksigner` подписывает.

## Подпись

`android/keystore.jks`, пароль `helixcontrol`, алиас `helix`. Ключ лежит в
репозитории намеренно: иначе следующая сборка подпишется другим ключом и Android
откажется ставить обновление поверх. Это самодельная подпись для установки
«из файла», не для Google Play — и да, любой, у кого есть репозиторий, может
подписать свой apk тем же ключом. Для личного пульта это приемлемо, для магазина
приложений — нет.

## Установка на телефон

1. Открыть ссылку на apk в браузере телефона.
2. Разрешить установку из этого источника (Android спросит сам).
3. Открыть Helix, вставить ключ доступа, «Подключиться».

Дальше ключ хранится на телефоне, приложение открывается сразу на панели.

## Вместо apk

Тот же интерфейс открывается в браузере телефона по адресу хоста + `/control`.
Через меню браузера «Добавить на главный экран» он ставится как PWA: своя иконка,
полноэкранный режим, без адресной строки. Функционально это то же самое, что apk,
но обновляется само вместе с хостом.
