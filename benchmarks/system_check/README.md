# Комплексная проверка glyftix

Запускайте из корня проекта в Linux. Потребуются зависимости glyftix с NER, Tesseract с rus и eng, Poppler, шрифты DejaVu, Node.js, Playwright с установленным Chromium, python-docx и reportlab. При измерении версии 0.23.0 использованы Python 3.13.5, Tesseract 5.5.0, Playwright 1.66.0, python-docx 1.2.0 и reportlab 5.2.0.

```bash
set -e
export OPENBLAS_NUM_THREADS=1 OMP_THREAD_LIMIT=1
export OUT="$(mktemp -d "$HOME/glyftix-benchmark.XXXXXX")"
mkdir -p "$OUT/cases" "$OUT/results" "$OUT/logs"
for part in text transfer repeat images dense files browser diagnose metrics explorer
do
  python3 -m "benchmarks.system_check.$part" > "$OUT/logs/$part.log" 2>&1
done
echo "$OUT/index.html"
```

Данные создаются локально. Вкладка в browser.py работает на подставной странице в отдельном временном профиле. Указанный домен нужен для загрузки расширения. Содержимое не отправляется внешней модели. Все примеры синтетические. Не подменяйте их реальными данными, поскольку файлы результатов и просмотрщик содержат открытый текст. Публикация отчёта PDF выполняется отдельно.

## Что читать

- В cases лежат источники и эталоны. Текстовые смещения задаются полуинтервалами в кодовых точках Python. В изображениях сохраняются рамки подписей, целей и безопасных полей. Строки и форматы повторяют данные намеренно.
- В results/summary.json находятся агрегаты, в results/issues.csv — отклонения по профилям. Поле ok текста и документов требует точного множества совпадений, без проверки действия. Поле full измеряет покрытие исходных символов. Срабатывание по неверному классу одновременно даёт пропуск истинного класса и лишнее совпадение.
- В transfer часть контекста неоднозначна. Метки задаются намерением тестового автора. В основной серии банковские и налоговые номера включают варианты с верной и неверной контрольной суммой. Подбор чисел не означает проверку действительности документов.
- В images и dense сравнение проводится до наложения обратимых меток. Проверяются изменённые пиксели штрихов. Оценка OCR использует первый проход, центры слов, регистр, пробелы и дефисы нормализуются. Локальная диагностика diagnose повторно проверяет подозрительные метки и один пример геометрии.
- В files все документы после извлечения намеренно сравниваются с эталоном. Экспорт для диагностики выполняется даже при ошибке формы, кроме запрета политикой. В browser проверяются реальные события прикрепления к тестовой странице. Только results/received содержит копии, полученные этой страницей.
- Прогон repeat дважды сверяет классы, границы и действия контекстного профиля с первым запуском. Проверка повторяемости не оценивает полноту. При сравнении версий не подмешивайте проверочные шаблоны в обучение.

Отдельно можно выполнить `python3 -m unittest discover`, сценарии `python3 -m browser_tests.smoke`, `python3 -m browser_tests.context_engine`, `python3 -m browser_tests.documents`, `python3 -m browser_tests.dashboard`, `python3 -m browser_tests.fingerprint`, `python3 -m browser_tests.incidents`, `python3 -m browser_tests.mascot`, `python3 -m browser_tests.reversible`, `python3 -m browser_tests.uploads` и скрипты `node browser_tests/vault.cjs`, `node browser_tests/first_send.cjs`, `node browser_tests/vision_chunks.cjs`.
