"""Local extraction only. Never copy source containers to the output."""

import base64
import io
import os
import re
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from defusedxml.ElementTree import fromstring

MAX_BYTES = 4 * 1024 * 1024
MAX_TEXT = 12000
MAX_PAGES = 6
OCR_ROOT = Path(__file__).resolve().parents[1] / ".deps/ocr/usr"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class DocumentError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise DocumentError(message)


def office(data, kind):
    with ZipFile(io.BytesIO(data)) as z:
        files = z.infolist()
        require(
            len(files) <= 500
            and sum(i.file_size for i in files) <= 12 * 1024 * 1024
            and len(set(z.namelist())) == len(files),
            "Слишком сложный или большой документ Office.",
        )
        require(
            not any(
                i.flag_bits & 1 or i.filename.lower().endswith("vbaproject.bin")
                for i in files
            ),
            "Файлы с макросами или шифрованием не поддерживаются.",
        )

        def xml(path):
            return fromstring(z.read(path), forbid_dtd=True)

        if kind == "docx":
            root = xml("word/document.xml")
            rows = []
            for p in root.iter(W + "p"):
                row = "".join(
                    n.text or ""
                    if n.tag == W + "t"
                    else "\t"
                    if n.tag == W + "tab"
                    else "\n"
                    if n.tag == W + "br"
                    else ""
                    for n in p.iter()
                )
                rows.append(row)
            return "\n".join(rows)
        sheets = sorted(
            f for f in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", f)
        )
        require(
            len(sheets) == 1,
            "Выберите одну таблицу и сохраните её в отдельный XLSX или CSV.",
        )

        def rich(node):
            return "".join(n.text or "" for n in node.iter(X + "t"))

        strings = (
            [rich(n) for n in xml("xl/sharedStrings.xml").iter(X + "si")]
            if "xl/sharedStrings.xml" in z.namelist()
            else []
        )
        root = xml(sheets[0])
        if "xl/workbook.xml" in z.namelist():
            tabs = list(xml("xl/workbook.xml").iter(X + "sheet"))
            require(
                len(tabs) == 1 and tabs[0].get("state", "visible") == "visible",
                "Выберите один видимый лист.",
            )
        require(
            not any(
                el.get("hidden", "0") not in {"0", "false"}
                for el in root.iter()
                if el.tag in (X + "row", X + "col")
            ),
            "Есть скрытые строки или столбцы. Проверьте их перед передачей.",
        )
        require(
            root.find(".//" + X + "f") is None,
            "В XLSX есть формулы. Сохраните копию со значениями без формул.",
        )
        rows = []
        size = 0
        for row in root.iter(X + "row"):
            number = int(row.get("r", len(rows) + 1))
            require(len(rows) < number <= MAX_TEXT, "Проверьте номера строк в XLSX.")
            size += number - len(rows) - 1
            rows.extend([""] * (number - len(rows) - 1))
            cells = []
            for c in row.findall(X + "c"):
                ref = re.fullmatch(r"([A-Z]{1,3})\d+", c.get("r", ""))
                col = 0
                if ref:
                    for ch in ref[1]:
                        col = 26 * col + ord(ch) - 64
                else:
                    col = len(cells) + 1
                require(
                    len(cells) < col <= 256, "Проверьте расположение столбцов в XLSX."
                )
                value = c.findtext(X + "v", "")
                if c.get("t") == "s":
                    require(
                        value.isdecimal() and int(value) < len(strings),
                        "Не удалось прочитать строку XLSX.",
                    )
                    value = strings[int(value)]
                elif c.get("t") == "inlineStr":
                    value = rich(c)
                size += len(value) + col - len(cells)
                require(
                    size <= MAX_TEXT + 1,
                    "Таблица больше 12 000 символов. Разделите файл.",
                )
                cells.extend([""] * (col - len(cells) - 1))
                cells.append(
                    value.replace("\n", " ").replace("\r", " ").replace("\t", " ")
                )
            rows.append("\t".join(cells))
        return "\n".join(rows)


def run(args, data, env=None):
    try:
        # Linux native host. Bound parser memory and output without writing files to disk.
        limit = 16 * 1024 * 1024 if args[0] == "pdftoppm" else 512 * 1024
        with os.fdopen(os.memfd_create("glyftix"), "w+b") as result:
            subprocess.run(
                ["prlimit", "--as=805306368", f"--fsize={limit}", "--", *args],
                input=data,
                stdout=result,
                stderr=subprocess.DEVNULL,
                timeout=12,
                env=env,
                check=True,
            )
            require(result.tell() < limit, "Слишком большой результат распознавания.")
            result.seek(0)
            return result.read()
    except FileNotFoundError as e:
        raise DocumentError(
            "Установите poppler-utils для PDF и Tesseract с языками rus и eng для OCR."
        ) from e
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
        raise DocumentError(
            "Не удалось распознать файл. Проверьте формат, защиту и языки OCR."
        ) from e


def image_copy(data):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as im:
        require(
            im.width * im.height <= 12000000 and not getattr(im, "is_animated", False),
            "Нужно одно изображение до 12 мегапикселей.",
        )
        rgba = ImageOps.exif_transpose(im).convert("RGBA")
        white = Image.new("RGB", rgba.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        return white


def recognize(data, *, boxes=False, languages="rus+eng"):
    exe = OCR_ROOT / "bin/tesseract"
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    if exe.is_file():
        env.update(
            LD_LIBRARY_PATH=str(OCR_ROOT / "lib/x86_64-linux-gnu"),
            TESSDATA_PREFIX=str(OCR_ROOT / "share/tesseract-ocr/5/tessdata"),
        )
    return (
        run(
            [
                str(exe) if exe.is_file() else "tesseract",
                "stdin",
                "stdout",
                "-l",
                languages,
                "--psm",
                "6",
                *(["tsv"] if boxes else []),
            ],
            data,
            env,
        )
        .decode()
        .strip()
    )


def ocr(data):
    buf = io.BytesIO()
    image_copy(data).save(buf, "PNG")
    return recognize(buf.getvalue())


def pdf(data):
    info = run(["pdfinfo", "-"], data, dict(os.environ, LC_ALL="C"))
    pages = re.search(rb"(?m)^Pages:\s+(\d+)", info)
    require(
        pages and 1 <= int(pages[1]) <= MAX_PAGES, "Поддерживаются PDF до 6 страниц."
    )
    rows = []
    used = False
    for i in range(1, int(pages[1]) + 1):
        page = ["-f", str(i), "-l", str(i)]
        text = run(["pdftotext", *page, "-layout", "-", "-"], data).decode().strip()
        if not text:
            used = True
            text = ocr(
                run(
                    [
                        "pdftoppm",
                        *page,
                        "-scale-to",
                        "2100",
                        "-singlefile",
                        "-png",
                        "-",
                    ],
                    data,
                )
            )
        require(
            text,
            "На одной из страниц PDF не удалось получить текст. Проверьте оригинал.",
        )
        rows.append(text)
    return "\n\n".join(rows), used


def extract(kind, encoded):
    require(
        isinstance(encoded, str) and 0 < len(encoded) <= 5592408,
        "Выберите непустой файл до 4 МБ.",
    )
    data = base64.b64decode(encoded, validate=True)
    require(0 < len(data) <= MAX_BYTES, "Максимум 4 МБ.")
    used = False
    if kind in ("txt", "csv", "tsv"):
        text = data.decode("utf-8-sig")
    elif kind in ("docx", "xlsx"):
        text = office(data, kind)
    elif kind == "pdf":
        text, used = pdf(data)
    elif kind in ("png", "jpg", "jpeg", "webp"):
        text = ocr(data)
        used = True
    else:
        raise DocumentError("Этот формат пока не поддерживается.")
    require(
        text.strip() and "\0" not in text,
        "Нет читаемого текста. Для TXT и CSV нужна кодировка UTF-8.",
    )
    require(
        len(text) <= MAX_TEXT,
        "Больше 12 000 символов. Разделите файл, текст не обрезан.",
    )
    return {"text": text, "ocr": used}


def export_docx(text):
    """Build a clean text-only document without reusing any source relationships."""
    from xml.sax.saxutils import escape

    require(
        isinstance(text, str)
        and 0 < len(text) <= 50000
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text),
        "Неверный размер или содержимое текста.",
    )
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        body = "".join(
            '<w:p><w:r><w:t xml:space="preserve">'
            + escape(line).replace("\t", '</w:t><w:tab/><w:t xml:space="preserve">')
            + "</w:t></w:r></w:p>"
            for line in text.replace("\r\n", "\n").split("\n")
        )
        z.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{W[1:-1]}"><w:body>{body}</w:body></w:document>',
        )
    return {"encoded": base64.b64encode(buf.getvalue()).decode()}


def process(message):
    try:
        if message["op"] in {"wait-reply", "save-reply", "save-blob"}:
            from . import replies

            return replies.process(message)
        if message["op"] in {"read-table", "write-table"}:
            from . import tables

            return (
                tables.parse(message)
                if message["op"] == "read-table"
                else tables.export(message)
            )
        if message["op"] == "export-docx":
            return export_docx(message["text"])
        return extract(message["kind"], message["encoded"])
    except DocumentError as exc:
        return {"error": str(exc)}
    except Exception:  # noqa: BLE001 - decoder errors may include document contents
        return {
            "error": "Не удалось прочитать документ. Проверьте формат, кодировку и установку компонентов."
        }
