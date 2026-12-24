# Перенос алгоритмов в другую программу

Вычислительный пакет b4pn/domain работает на Python 3.12 без внешних библиотек.
Внутри проекта используйте `from b4pn import domain`. Для другого проекта можно
перенести каталог domain целиком с __init__.py и переименовать его, например
в parts. В таком случае первая строка примера станет `import parts as domain`.
Зафиксируйте исходный коммит в документации проекта-потребителя, чтобы сверять
будущие обновления. Независимую версию модуля не выпускаем.

## Переход на объединённый парсер

Внутренние модули `domain.passive` и `domain.markings` удалены. Функции `search` и `quartz_kind`, класс `Markings` и остальные публичные имена доступны через `domain`. Например, после `from b4pn import domain` вызывайте `domain.Markings(rows)`. Изменения контракта `parse` и `search` описаны ниже.

## Пример без файлов и сервера

Пример проверяется из корня командой `python -m doctest docs/reuse.md`.

```pycon
>>> from b4pn import domain
>>> name = "Резистор 4K7 1% 0402"
>>> row = dict(pn="240001", name=name, specs=domain.parse(name)["specs"])
>>> row["specs"]["resistance"]["value"]
'4700'
>>> engine = domain.Matcher([row], virtual_only=True)
>>> hits, suggestions = engine.candidates("4K7 1% 0402")
>>> [hit["pn"] for hit in hits]
['240001']
>>> weights = domain.normalize_weights({})
>>> domain.compare_specs(row["specs"], row["specs"], {}, weights)
(100, {})
>>> rule = dict(mode="lookup", manufacturer="Example", series="R", enabled=True, kind="Резистор", entries={"RX001": {"resistance": "4700"}})
>>> _ = domain.validate(rule)
>>> domain.decode(rule, "RX001")["specs"]["resistance"]["value"]
'4700'

```

## Контракт

- `parse(description)` возвращает только `specs` и `unknown`. Уберите аргумент `extract_pn`. Передавайте описание без внутреннего PN. Поля `name`, `pn` и при необходимости `virtual` задавайте отдельно. Для вычисления последнего используйте `domain.is_virtual(code)`.
- `domain.search(rows, query)` ищет по характеристикам из `query["specs"]`. Для отбора по PN сравнивайте полное строковое значение номера. Перед построением индекса задайте уникальные непустые строковые PN.
- Используйте строки для обозначений и числовых значений характеристик. Физические величины представлены словарём с value и unit. Сравнивайте значения после приведения к единицам из schema.py.
- Matcher строит индекс по коллекции строк один раз. Перестройте его при смене каталога. По умолчанию локальные файлы, решения и настройки пользователя не загружаются. Для повторения прикладного сценария передайте mappings, ignored, config, minimum, weights и aliases из своего источника. Образец загрузки находится в supply/matching.py.
- candidates возвращает кандидатов и подсказки отдельно. Не назначайте PN автоматически по первой подсказке. Для принятия решения с учётом приоритетов и ручного выбора изучите Matcher.resolve и его вызов в supply/batch.py.
- compare_specs возвращает процент и различия. При отсутствии оцениваемых полей процент может быть None. Полнота сравнения не гарантирует взаимозаменяемость компонентов.
- validate и check могут нормализовать переданный словарь правила. Для сохранения исходного объекта используйте копию. decode может вернуть None или неполный результат. Перед использованием проверяйте complete.
- Прикладные пакеты storage, catalog, knowledge, supply и web используют инфраструктуру B4COM. В отдельную программу переносится именно domain. Пример с изолированным Python без site-packages есть в tests/test_layout.py.
