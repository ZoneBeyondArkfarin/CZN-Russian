# Исследование существующих инструментов CZN

Дата проверки: 2026-12-02. Источники: публичные GitHub API (метаданные, дерево main) и raw-файлы по зафиксированным SHA. APK/EXE не запускались; устройство не использовалось; тесты сторонних проектов не выполнялись. README — свидетельство заявления автора, тестовый код — свидетельство предусмотренной проверки, а не независимое подтверждение её успешного выполнения.

## NineS11942/ChaosZero-Toolkit

- [Дерево 46498080](https://github.com/NineS11942/ChaosZero-Toolkit/tree/46498080aaac67b633ffbc2cf7fd90b1e102f37f), [LICENSE](https://github.com/NineS11942/ChaosZero-Toolkit/blob/46498080aaac67b633ffbc2cf7fd90b1e102f37f/LICENSE): MIT по GitHub API.
- [README_EN](https://github.com/NineS11942/ChaosZero-Toolkit/blob/46498080aaac67b633ffbc2cf7fd90b1e102f37f/README_EN.md) описывает PC data.pack/PLPcK, многотомные архивы, извлечение KO, TSV, замену китайского языка, GUI и повторную упаковку после обновлений.
- [Зависимости](https://github.com/NineS11942/ChaosZero-Toolkit/blob/46498080aaac67b633ffbc2cf7fd90b1e102f37f/py/requirements.txt): numpy, customtkinter, opencc; Python 3.10+ по README. Дерево содержит исходники unpack_data.py, rebuild_ko_to_zht.py, rebuild_bundle.py и Windows-сборки.
- Заявленные 68 000+ ресурсов относятся ко всему архиву, а не количеству строк. Скриншоты и README не подтверждают Android или русский язык. TSV из репозитория не следует копировать: лицензия кода не доказывает право на оригинальные игровые тексты.

## yporoc/ChaosZeroNightmare-Toolkit-Android

- [Дерево 68df36c8](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/tree/68df36c81e16142468631eec272bdb130f7a34ac), [README](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/README.md), [LICENSE](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/LICENSE): GPLv3; [иконки](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/LICENSE-ASSETS) отдельно CC BY-NC-SA 4.0.
- [Gradle](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/app/build.gradle.kts): Kotlin, Compose, AIDL, Shizuku, OpenCC4j, Java 17, minSdk 24, targetSdk 36, compileSdk 37 minor 1, arm64-v8a/x86_64, versionName 0.0.2. Нативный C/zstd; [NOTICE](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/NOTICE) отдельно перечисляет зависимости.
- README заявляет проверенные build 88 и 126, работу через Shizuku без root, восстановление из резервной копии, замену перевода при официальном обновлении. 39 мест текста в изображениях не обрабатываются; 117 результатов OpenCC4j отличаются от PC-конвертации. Это данные автора, не наши измерения.
- [TextDb.kt](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/app/src/main/kotlin/yporoc/czntoolkit/patcher/engine/TextDb.kt) подтверждает наличие парсера PLPcK v1, хранение ключей, flags и хвоста; пересборщик принимает новые значения. Это не доказывает, что контейнер Android допускает произвольное увеличение текста.
- [ZhcnB126Test.kt](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Android/blob/68df36c81e16142468631eec272bdb130f7a34ac/app/src/test/java/yporoc/czntoolkit/patcher/ZhcnB126Test.kt) требует неизменной длины каждого преобразованного значения, декомпрессии, тома, набора ключей и хвоста (38 байт для build 126, нулевой для 88). Проверяется идемпотентность. README прямо указывает, что реальные fixtures и PC-эталоны не распространяются; без них тесты падают. Это существенный барьер для русского языка: произвольные UTF-8 строки имеют другую длину. Поддержку русского нельзя выводить из работы OpenCC.
- Termux-скрипт не входит в этот репозиторий; перенос приложения в CLI и доступ через Shizuku требуют отдельной проверки. Текущая версия игры и конкретное устройство не проверены.

## yporoc/ChaosZeroNightmare-Toolkit-Extra

- [Дерево c3f9edb3](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Extra/tree/c3f9edb3190a9af2a7789a2e10b2dff5d3ca6e20), [README](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Extra/blob/c3f9edb3190a9af2a7789a2e10b2dff5d3ca6e20/README.md), [LICENSE](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Extra/blob/c3f9edb3190a9af2a7789a2e10b2dff5d3ca6e20/LICENSE): GPLv3 по API и README.
- [requirements.txt](https://github.com/yporoc/ChaosZeroNightmare-Toolkit-Extra/blob/c3f9edb3190a9af2a7789a2e10b2dff5d3ca6e20/requirements.txt): numpy, CustomTkinter, opencc-python-reimplemented, pefile, zstandard, xxhash, PyInstaller; версии закреплены.
- Дерево содержит ssra_zhcn.py, GUI, инструменты PLPcK и изменения игровых скриптов. README заявляет SSRA-конвертацию официального традиционного китайского в упрощённый с неизменным размером тома. Это PC-инструмент и источник Android-порта по README Android.
- Функции изменения скорости, пропуска анимаций и модификации EXE вне целей русификации. Не переносить их. Русский язык и актуальная версия Android не подтверждены.

## FloquDAI/SKADI

- [Дерево b6d57faa](https://github.com/FloquDAI/SKADI/tree/b6d57faaf39514bf865b53f858008083b5d00240), [news.json](https://github.com/FloquDAI/SKADI/blob/b6d57faaf39514bf865b53f858008083b5d00240/news.json).
- В дереве Android APK 1.0.0–1.0.4, Windows ZIP 0.1.0–1.0.3 и news.json; исходники, README и LICENSE не найдены. GitHub API возвращает license=null. Стек и механизм локализации по этим данным не установлены. news.json содержит тестовое уведомление от 27.10.2026.
- Наличие бинарников подтверждает распространение пакетов, но не их функциональность, безопасность, скорость или поддержку конкретного build. Не использовать как зависимость и не извлекать из бинарников чужой перевод без разрешения.

## Вывод и границы

PC PLPcK и Android SSRA нельзя считать взаимозаменяемыми. Отдельно проверяются структура ресурсов, кодировки, полнота ключей, ограничения длины, наличие кириллицы в шрифте, интерфейс и условия использования игры. MIT/GPL относятся к лицензируемому коду; игровые тексты, изображения и шрифты требуют отдельного разрешения или законного основания. При распространении производного GPL-кода соблюдать GPLv3, включая предоставление соответствующего исходного кода. Не распространять игровые архивы, ключи доступа, оригинальные тексты или чужие переводы. Не заявлять рабочую установку до проверки на разрешённых образцах.

В своём прототипе добавлен независимый read-only разбор структуры PLPcK v1 по публичному описанию `TextDb.kt`: magic, 43 байта заголовка, 5-байтовые головы хеш-цепочек, 15-байтовые заголовки элементов. Он демонстрируется только на синтетических бинарных данных (`tests/test_plpck.py`); готовность к действующему Android SSRA-контейнеру **не установлена**.
