# Архитектура приложения

Приложение выпускается целиком. Версия задаётся в app_version.py. Встроенная
вкладка MPN использует тот же сервер и ту же версию. Для независимой разработки
используйте [ветку задачи](branches.md). Для использования алгоритмов в другом
проекте см. [контракт вычислительного пакета](reuse.md).

## Откуда начинать изменение

Все пути в таблице указаны относительно b4pn/. Каждая строка описывает путь
от пользовательской операции к её реализации.

| Что меняем | Где смотреть | Основные тесты в tests/ |
| --- | --- | --- |
| Типы, единицы, подписи, поля сравнения и MPN | domain/schema.py | test_matching, test_parsing |
| Извлечение параметров | domain/parser.py извлекает характеристики и маркировки. Допуск и статус определяет classification.py | test_parsing, test_catalog |
| Порог, веса и сравнение | storage/preferences.py загружает настройки, domain/comparison.py сравнивает поля и маркировки, domain/matching.py применяет порог поиска | test_options, test_matching |
| Расшифровка MPN | web/decoder_adapter.py связывает каталог с библиотекой storage/mpn_rules.py. Алгоритмы в domain/mpn.py, обновление поставляемых правил в storage/release_data.py | test_mpn, test_mpn_rules, test_release_data |
| Поиск | catalog/search.py использует индекс Markings из domain/matching.py | test_catalog, test_options |
| Загрузка XLSX | excel_io.py и catalog/importer.py. Перед записью catalog/integrity.py проверяет расхождения | test_catalog, test_options |
| Повторный разбор и группы замен | catalog/reparse.py и catalog/consolidation.py | test_catalog, test_consolidation |
| Подбор по поставке | supply/jobs.py создаёт снимок, batch.py обходит книгу, matching.py загружает данные для domain/matching.py | test_supply_excel, test_matching |
| Ручные решения | knowledge/mappings.py хранит связи, dictionary.py загружает настройки, corrections.py проверяет правки, service.py управляет предпочтениями и аналитикой. domain/knowledge.py применяет переданные правила в памяти | test_knowledge, test_workspace |
| Продолжение поставки | supply/session.py сохраняет снимок и прогресс, web/transfer.py обслуживает перенос данных и настроек | test_workspace |
| Сохранение файлов | paths.py задаёт корни и миграции, storage/json_io.py заменяет JSON через временный файл, storage/catalog.py отвечает за строки, контрольную копию и варианты названий | test_storage |
| Общая база и восстановление | storage/shared.py управляет блокировкой и выбором базы, storage/backups.py создаёт и восстанавливает снимки | test_shared_storage, test_storage |

## Одинаковые названия в разных папках

- `domain/matching.py` принимает данные в памяти. `supply/matching.py` загружает настройки и каталог для этого алгоритма. `scripts/batch.py` запускает обработку из терминала.
- `domain/mpn.py` проверяет и декодирует правило. `storage/mpn_rules.py` хранит правила. `web/decoder_adapter.py` связывает результат с поиском PN. Редактор находится в `static/decoders.js`, его разметка в `resources/decoder_panel.html`.
- `domain/knowledge.py` применяет переданные решения. Папка `knowledge/` отвечает за управление ими. Для ручных соответствий смотрите `knowledge/mappings.py` и `static/mappings.js`.
- Команда `scripts/import_catalog.py` вызывает `catalog/importer.py`. Перед подтверждением изменений проверьте результаты сверки в `catalog/integrity.py`.

## Правила зависимостей

- domain использует только стандартную библиотеку и относительные импорты внутри пакета. Передавайте строки каталога и настройки явно. Пакет должен работать без HTTP, Excel, путей и рабочей базы.
- storage работает с файлами и может использовать domain. Обратные импорты из web, supply, catalog и knowledge запрещены внутри storage.
- knowledge не зависит от catalog и supply. Каталог не зависит от поставок. Для совместной логики сначала определите, работает ли она с данными в памяти или требует файлов.
- Только web управляет HTTP. В server.py находятся маршруты и жизненный цикл вкладок. actions.py распределяет прикладные команды. Корневой webapp.py служит точкой входа для start.cmd и PyInstaller.
- Статические скрипты загружаются с defer в порядке index.html и используют общую область видимости. app.js объявляет общие функции, catalog.js отвечает за каталог, session.js за предпросмотр и восстановление, database.js за импорт и управление хранилищем. При добавлении скрипта обновите index.html и ASSETS в web/server.py.
- Данные и ресурсы разделены. В EXE ресурсы читаются из каталога распаковки, пользовательские данные лежат рядом с исполняемым файлом. См. [структуру данных](data.md).

## Как проследить разбор строки

В [parser.py](../b4pn/domain/parser.py) начните с `parse()`. Она передаёт полное описание в `parse_description()`. Если семейство или модель не определяют результат, `parse_by_parameters()` последовательно извлекает общие поля, вызывает обработчик типа и проверяет корпус и производителя. Остаток строки попадает в `unknown`.

[Поиск каталога](../b4pn/catalog/search.py) для запроса из одних цифр объединяет результаты `search_by_pn()` и `search_by_marking()`. Точное совпадение PN сохраняет первое место после фильтрации и сортировки. В поставке начальные цифры всегда остаются частью описания. См. [ADR-0003](decisions/0003-numeric-search.md).

Для поиска по одному обозначению используйте `query_marking()`. Например, запрос `STM32F103C8T6` допускает поиск без семейства. При разборе строки каталога `parse()` оставляет такое обозначение в `unknown`. Границы модулей описаны в [ADR-0001](decisions/0001-component-parsing.md).

## Как расширить программу

1. Для нового параметра добавьте подпись и единицу в domain/schema.py. В FIELDS включайте только параметры подбора. Для характеристик, доступных только в дешифраторе, используйте MPN_FIELDS_EXTRA, MPN_LABELS_EXTRA и MPN_UNITS_EXTRA.
2. Добавьте положительные и неоднозначные примеры. Проверьте старые обозначения и отсутствие значения. Подбор использует также DESCRIPTIVE из domain/parser.py. Отдельно проверьте загрузку существующих настроек и ручных правок.
3. Изменение парсера не даёт разрешения переписывать каталог. Импорт сохраняет прежние позиции, пересчёт выполняется отдельной операцией с предварительным просмотром.
4. Запустите целевые тесты, затем python -m unittest discover -s tests и [сквозную проверку](../README.md#проверки). CI выполняет Ruff, тесты Python и проверку синтаксиса JS. Edge с контрольным каталогом выполняется локально.
5. Новые ресурсы должны попадать в scripts/build_release.py и B4COM-PN.spec. Проверка временной папки в test_layout не создаёт EXE.

## Переход со старых путей

| Раньше | Теперь |
| --- | --- |
| b4pn.catalog.import_catalog | b4pn.catalog.importer |
| b4pn.storage.rules | b4pn.storage.mpn_rules |
| b4pn.parsing | b4pn.domain |
| b4pn.components | b4pn.domain.schema и b4pn.domain.classification |
| b4pn.comparison | b4pn.domain.comparison и b4pn.storage.preferences |
| b4pn.decoder.decode и b4pn.decoder.process | b4pn.domain.decode и b4pn.storage.mpn_rules.process |
| b4pn.storage.data_paths | b4pn.paths |
| b4pn.storage.records.read и write | b4pn.storage.json_io.read и b4pn.storage.catalog.write |
| b4pn.storage.integrity | b4pn.catalog.integrity для сверки, b4pn.storage.json_io для записи |
| b4pn.web.webapp | b4pn.web.server |

Команды start.cmd, update.cmd, check.cmd и build_release.cmd сохранены.
Служебные Python-скрипты запускаются из корня как модули. Например,
`python -m scripts.batch "поставка.xlsx"` или `python -m scripts.pn "4K7 0402"`.
Команда scripts.pn разбирает только текст. Для запуска интерфейса используйте start.cmd.
