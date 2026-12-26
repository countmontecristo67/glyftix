"""Generate independent Office/PDF sources, verify extraction, masking and reimport."""

import base64
import csv
import json
from time import perf_counter

from docx import Document
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from glyftix import documents, tables
from glyftix.personal.policy import evaluate

from .text import CUES, OUT, PROFILES, example, number, score


def make(path, rows):
    fmt = path.suffix[1:]
    if fmt == "xlsx":
        import xlsxwriter

        with xlsxwriter.Workbook(path) as book:
            sheet = book.add_worksheet("Пример")
            title = book.add_format(
                {"bold": True, "font_color": "white", "bg_color": "#203656"}
            )
            sheet.set_column(0, 4, 30)
            for i, row in enumerate(rows):
                for j, v in enumerate(row):
                    sheet.write_string(i, j, v, title if i == 0 else None)
    elif fmt in ("csv", "tsv"):
        with path.open("w", newline="", encoding="utf-8-sig") as out:
            csv.writer(
                out, delimiter=";" if fmt == "csv" else "\t", quoting=csv.QUOTE_ALL
            ).writerows(rows)
    elif fmt == "docx":
        doc = Document()
        for row in rows:
            p = doc.add_paragraph()
            title, sep, value = row[0].partition(": ")
            p.add_run(title + sep).bold = True
            p.add_run(value[:4])
            p.add_run(value[4:])
        doc.save(path)
    else:
        pdf = Canvas(str(path), invariant=True)
        for i, row in enumerate(rows):
            if i and i % 20 == 0:
                pdf.showPage()
            pdf.setFont("Test", 11)
            pdf.drawString(40, 790 - 30 * (i % 20), row[0])
        pdf.save()


def source(i, table):
    parts = []
    kind = list(CUES)[i % 6]
    label = CUES[kind][1 + i // 6 % 4]
    mode = "numeric" if i < 24 else ("split", "contacts", "clean", "block")[i % 4]
    if table:
        header = {
            "numeric": label,
            "split": "Серия паспорта РФ",
            "contacts": "Email",
            "clean": "Артикул",
            "block": "Пароль",
        }[mode]
        parts.append(
            "ID\t"
            + header
            + "\t"
            + ("Номер" if mode == "split" else "Код партии")
            + "\tСтатус"
        )
    for j in range(24):
        v = number(kind, i * 100 + j + 3000)
        code = f"00063{i:02}{j:03}"
        if j or table:
            parts.append("\n")
        if table:
            parts.append(str(j + 1) + "\t")
        if mode == "numeric":
            if not table:
                parts.append(label + ": ")
            parts.append((kind, v))
        if mode == "contacts":
            if not table:
                parts.append("Почта: ")
            parts.append(("EMAIL", f"team{i}.{j}@example.org"))
        if mode == "split":
            if not table:
                parts.append("Паспорт: серия ")
            parts.extend(
                [
                    ("PASSPORT", f"00{j:02}"),
                    "\t" if table else ", номер ",
                    ("PASSPORT", f"00{i:02}{j:02}"),
                ]
            )
        if mode == "clean":
            parts.extend(["" if table else "Артикул: ", code])
        if mode == "block":
            parts.extend(["password=", ("CREDENTIAL", f"synthetic_data_{j:02}")])
        if table:
            if mode != "split":
                parts.append("\t" + code)
            parts.append("\tНа сверке" if j % 2 else "\tГотово")
    return example(str(i), mode, kind if mode == "numeric" else mode, parts)


def read(fmt, data):
    val = base64.b64encode(data).decode()
    if fmt in tables.FORMATS:
        return tables.parse({"kind": fmt, "encoded": val})["text"]
    return documents.extract(fmt, val)["text"].replace("\n\n", "\n")


def run():
    pdfmetrics.registerFont(
        TTFont("Test", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    )
    root = OUT / "cases/files"
    root.mkdir(exist_ok=True)
    (OUT / "results/files").mkdir(exist_ok=True)
    with (
        (OUT / "results/files.jsonl").open("w") as out,
        (OUT / "cases/files.jsonl").open("w") as manifest,
    ):
        for fmt in ["csv", "tsv", "xlsx", "docx", "pdf"]:
            table = fmt in tables.FORMATS
            for i in range(36):
                c = source(i, table)
                path = root / f"{fmt}-{i:02}.{fmt}"
                c["id"] = path.name
                print(json.dumps(c, ensure_ascii=False), file=manifest)
                rows = [line.split("\t") for line in c["text"].splitlines()]
                make(path, rows)
                data = path.read_bytes()
                start = perf_counter()
                text = read(fmt, data)
                elapsed = (perf_counter() - start) * 1000
                for mode in ("base", "engine"):
                    p = PROFILES[mode]
                    item = {
                        "profile": mode,
                        "fmt": fmt,
                        "id": c["id"],
                        "family": c["family"],
                        "group": c["group"],
                        "parse_ms": round(elapsed, 2),
                        "read_ok": text == c["text"],
                    }
                    if item["read_ok"]:
                        item.update(score(c, p))
                        masked = evaluate(p, text)["masked"]
                        if masked is not None:
                            check = evaluate(p, masked)
                            item["rescan"] = (
                                check["action"] == "ALLOW" and check["count"] == 0
                            )
                            if table:
                                result = tables.export(
                                    {
                                        "kind": fmt,
                                        "text": masked,
                                        "delimiter": ";" if fmt == "csv" else "\t",
                                    }
                                )
                            else:
                                result = documents.export_docx(masked)
                            target = fmt if table else "docx"
                            copy = base64.b64decode(result["encoded"])
                            item["export_ok"] = read(target, copy) == masked
                            item["shape"] = [
                                len(l.split("\t")) for l in masked.splitlines()
                            ] == [len(row) for row in rows]
                            if mode == "engine":
                                (
                                    OUT / f"results/files/{path.stem}.{target}"
                                ).write_bytes(copy)
                    print(json.dumps(item), file=out, flush=True)
            print(fmt, flush=True)


if __name__ == "__main__":
    run()
