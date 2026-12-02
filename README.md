# CZN-Russian

Инфраструктура для контекстной русской локализации **Chaos Zero Nightmare**: извлечение доступных текстовых источников, JSONL-каталог, локальный SQLite-индекс, инкрементальная синхронизация, техническая валидация и обратимая работа с тестовым снимком ресурсов.

**Текущий статус: работающий прототип на искусственных файлах.** Дополнительно есть экспериментальный строго читающий парсер структуры `PLPcK v1`. Утверждённого декодера/упаковщика Android-контейнеров, подтверждённой совместимости с текущей игрой и действующего установщика патча в игру пока нет. Не проверялись реальные ресурсы телефона. ADB и эмуляторы не используются.

## Быстрый запуск на Linux

Нужен Python 3.10+. Зависимостей, скачиваемых при выполнении программы, нет.

```bash
git clone https://github.com/ZoneBeyondArkfarin/CZN-Russian.git
cd CZN-Russian
PYTHONPATH=src python -m czn_localizer doctor
PYTHONPATH=src python -m czn_localizer inspect tests/fixtures/sample
PYTHONPATH=src python -m czn_localizer extract tests/fixtures/sample --locale en --catalog local/catalog.jsonl --index local/index.sqlite
PYTHONPATH=src python -m czn_localizer status local/catalog.jsonl
```

Отредактируйте записи `local/catalog.jsonl`: для переведённой и проверенной строки заполните поле `translation`, а `state` установите в `approved`. Это ручное утверждение после редакторской проверки. JSONL является основным источником; SQLite можно пересоздать командой `sync`.

```bash
PYTHONPATH=src python -m czn_localizer validate local/catalog.jsonl
PYTHONPATH=src python -m czn_localizer build tests/fixtures/sample --catalog local/catalog.jsonl --output local/stage
```

`build` пишет отдельную папку с текстовыми ресурсами и манифестом SHA-256. Нетронутые файлы сохраняются побайтово. Перед обратным преобразованием проверяются исходные значения и указатели; устаревшие исходники приводят к отказу сборки.

Для **локальной, законно полученной** текстовой базы с подтверждённой сигнатурой `PLPcK` доступен отдельный экспериментальный режим чтения:

```bash
PYTHONPATH=src python -m czn_localizer inspect /path/to/text.db
PYTHONPATH=src python -m czn_localizer plpck-extract /path/to/text.db --locale ko --catalog local/ko.jsonl --index local/ko.sqlite
```

Он проверяет границы заголовка и цепочек записей, извлекает только значения, успешно декодируемые как UTF-8, и сохраняет бинарные ключи в шестнадцатеричном виде. Проверен на искусственных байтах. Реальные версии, SSRA-внешние архивы, шифрование, упаковка и изменения размера строк **не поддерживаются**. Из такого каталога нельзя собрать патч для игры.

Для **тестового** применения создайте копию `tests/fixtures/sample` в отдельном каталоге, добавьте пустой файл `.czn-test-target`, затем:

```bash
PYTHONPATH=src python -m czn_localizer apply local/stage /path/to/local/test-target
PYTHONPATH=src python -m czn_localizer apply local/stage /path/to/local/test-target --execute
PYTHONPATH=src python -m czn_localizer restore /path/to/local/test-target --execute
```

Без `--execute` команды только показывают dry-run. Применение в каталоге установленной игры заблокировано отсутствием специального проверенного адаптера.

## Обновления источников

```bash
PYTHONPATH=src python -m czn_localizer sync /path/to/new/text-snapshot --locale en --catalog local/catalog.jsonl --index local/index.sqlite --dry-run
PYTHONPATH=src python -m czn_localizer sync /path/to/new/text-snapshot --locale en --catalog local/catalog.jsonl --index local/index.sqlite
```

Неизменённые утверждённые переводы сохраняются. Изменённые источники переходят в `needs_review` с сохранённым переводом. Для совпадения текста после изменения ID возможен только кандидат, который требует ручной проверки; удалённые записи архивируются. Все персональные снимки, базы и патчи держите в игнорируемой Git папке `local/`.

## Контекстная и редакторская работа

`localization/` содержит чистые шаблоны глоссария, базы персонажей, энциклопедии мира и реестра неоднозначностей. Заполняйте их исключительно данными с подтверждёнными источниками. Роль исследователя — собирать контекст, переводчика — работать над сценой целиком, редактора — независимо улучшать русский язык, QA — проверять переменные, числа, теговую разметку и UI.

См. [исследование форматов](docs/research.md), [архитектуру](docs/architecture.md), [рекомендации по переводу](docs/localization-guide.md), [Termux](docs/termux.md) и [журнал фактических проверок](docs/qa-evidence.md).

## Тестирование и права

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

В тестах используются вымышленные строки. Репозиторий не содержит оригинальные ресурсы игры. Перед распространением переводов необходимо проверить разрешения правообладателей и лицензии каждого используемого инструмента. Код других репозиториев не копируется автоматически.
