"""Normalise tabular uploads, rebuild copies only from checked cell values."""

import base64
import csv
import io
import re

from .documents import MAX_TEXT, extract, require

FORMATS = {"xlsx", "csv", "tsv"}


def parse(message):
    kind = message["kind"]
    require(kind in FORMATS, "Нужен XLSX, CSV или TSV.")
    text = extract(kind, message["encoded"])["text"]
    delimiter = "\t"
    if kind == "csv":
        first = text.splitlines()[0]
        delimiter = max(
            (",", ";", "\t"), key=lambda d: len(next(csv.reader([first], delimiter=d)))
        )
    if kind != "xlsx":
        rows = csv.reader(
            io.StringIO(text, newline=""), delimiter=delimiter, strict=True
        )
        text = "\n".join(
            "\t".join(re.sub(r"[\r\n\t]", " ", v) for v in row) for row in rows
        )
    require(
        text.strip() and len(text) <= MAX_TEXT, "Пустая или слишком большая таблица."
    )
    return {"text": text, "delimiter": delimiter}


def export(message):
    kind, text, delimiter = message["kind"], message["text"], message["delimiter"]
    require(
        kind in FORMATS and delimiter in ("\t", ",", ";") and 0 < len(text) <= MAX_TEXT,
        "Проверьте размер таблицы.",
    )
    require(
        not re.search(r"[\x00-\x08\x0b-\x1f]", text), "Недопустимый символ в таблице."
    )
    rows = [row.split("\t") for row in text.split("\n")]
    require(max(map(len, rows)) <= 256, "В таблице больше 256 столбцов.")
    if kind == "xlsx":
        import xlsxwriter

        out = io.BytesIO()
        with xlsxwriter.Workbook(out, {"in_memory": True}) as book:
            sheet = book.add_worksheet("Data")
            sheet.set_column(0, max(map(len, rows)) - 1, 24)
            for i, row in enumerate(rows):
                for j, v in enumerate(row):
                    if v:
                        sheet.write_string(i, j, v)
        data = out.getvalue()
    else:
        require(
            not any(
                re.match(r"\s*[=+@-]", v)
                and not re.fullmatch(r"[+-]\d+(?:[.,]\d+)?", v)
                for row in rows
                for v in row
            ),
            "В CSV возможна формула. Сохраните значения в XLSX.",
        )
        buf = io.StringIO(newline="")
        csv.writer(buf, delimiter=delimiter).writerows(rows)
        data = buf.getvalue().encode("utf-8-sig")
    return {"encoded": base64.b64encode(data).decode()}
