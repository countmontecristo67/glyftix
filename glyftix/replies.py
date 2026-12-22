"""Local XLSX reply recovery. Neither paths nor cell values are sent to the site."""

import base64
import hashlib
import io
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.ElementTree import fromstring

from .documents import MAX_BYTES, DocumentError, X, office, require

TOKEN = re.compile(r"\[[A-Z_]+_[1-9]\d{0,2}_[a-z]{12}\]")


def restore(data, pairs):
    # Reject complex workbooks before loading styles or materialising merged cells.
    text = office(data, "xlsx")
    require(
        len(text) <= 50000 and 0 < len(pairs) <= 100,
        "Проверьте размер книги и сеанс замен.",
    )
    with ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if name.endswith(".rels"):
                root = fromstring(archive.read(name), forbid_dtd=True)
                require(
                    not any(link.get("TargetMode") == "External" for link in root),
                    "Книга содержит внешние связи.",
                )
            if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                sheet = fromstring(archive.read(name), forbid_dtd=True)
                from openpyxl.worksheet.cell_range import CellRange

                area = 0
                for cell in sheet.iter(X + "mergeCell"):
                    span = CellRange(cell.get("ref"))
                    area += (span.max_row - span.min_row + 1) * (
                        span.max_col - span.min_col + 1
                    )
                    require(area <= 20000, "Слишком много объединённых ячеек.")
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(data), keep_links=False)
    require(
        len(book.worksheets) == 1 and not book.defined_names,
        "Нужна простая книга с одним листом.",
    )
    sheet = book.worksheets[0]
    require(
        sheet.max_row * sheet.max_column <= 100000
        and not sheet.data_validations.count
        and not len(sheet.conditional_formatting),
        "Сложная таблица не поддерживается.",
    )
    count = 0
    size = 0

    def replace(match):
        nonlocal count, size
        value = pairs.get(match[0])
        require(
            isinstance(value, str) and value,
            "Часть меток не принадлежит этому сеансу. Копия не создана.",
        )
        size += len(value)
        require(size <= 100000, "Слишком большой результат.")
        count += 1
        return value

    for row in sheet:
        for cell in row:
            require(
                cell.data_type != "f" and not cell.hyperlink,
                "Формулы и ссылки не поддерживаются.",
            )
            if (
                cell.data_type == "s"
                and isinstance(cell.value, str)
                and TOKEN.search(cell.value)
            ):
                value = TOKEN.sub(replace, cell.value)
                require(len(value) <= 32767, "Слишком длинное значение ячейки.")
                cell.value = value
                cell.data_type = "s"
    require(count, "В файле нет полных меток glyftix.")
    output = io.BytesIO()
    book.save(output)
    return output.getvalue(), count


def check_name(name):
    require(
        isinstance(name, str)
        and re.fullmatch(r"[\w ()-][\w ().-]{0,160}\.xlsx", name, re.IGNORECASE),
        "Нужен файл XLSX из папки Downloads.",
    )


def read_file(path):
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as file:
        meta = os.fstat(file.fileno())
        require(
            stat.S_ISREG(meta.st_mode)
            and meta.st_uid == os.getuid()
            and meta.st_nlink == 1
            and 0 < meta.st_size <= MAX_BYTES,
            "Нужен обычный XLSX до 4 МБ.",
        )
        data = file.read(MAX_BYTES + 1)
        require(len(data) == meta.st_size, "Размер файла изменился.")
        return data


def identity(path):
    info = path.lstat()
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_ctime_ns}"


def born_after(path, start):
    # Linux stat_result lacks birth time. ctime alone includes old edited files.
    stamp = subprocess.run(
        ["/usr/bin/stat", "--format=%.9W", "--", str(path)],
        capture_output=True,
        env={"LC_ALL": "C"},
        timeout=2,
        check=True,
    ).stdout.strip()
    return float(stamp) >= start


def publish(path, result, *, expected=None):
    """Expose only a complete private workbook. Never overwrite an earlier download."""
    fd, filename = tempfile.mkstemp(dir=path.parent, prefix=".glyftix-")
    temp = Path(filename)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(result)
            stream.flush()
            os.fsync(stream.fileno())
        if expected is not None:
            require(identity(path) == expected, "Файл изменился. Замена отменена.")
            os.replace(temp, path)
            return path
        for n in range(100):
            dest = path if not n else path.with_name(f"{path.stem} ({n}).xlsx")
            try:
                os.link(temp, dest)
            except FileExistsError:
                continue
            return dest
        raise DocumentError("Не удалось выбрать свободное имя.")
    finally:
        temp.unlink(missing_ok=True)


def process(message):
    folder = Path.home() / "Downloads"
    require(
        folder.is_dir() and not folder.is_symlink(), "Нет локальной папки Downloads."
    )
    if message["op"] == "save-blob":
        check_name(message["name"])
        data = base64.b64decode(message["encoded"], validate=True)
        require(0 < len(data) <= MAX_BYTES, "Книга больше 4 МБ.")
        result, count = restore(data, message["pairs"])
        preview = office(data, "xlsx")
        dest = publish(folder / message["name"], result)
        return {"saved": dest.name, "count": count, "preview": preview}
    if message["op"] == "wait-reply":
        allowed = set(message["keys"])
        require(
            0 < len(allowed) <= 100 and all(TOKEN.fullmatch(k) for k in allowed),
            "Нет активных меток.",
        )
        start = message["start"] / 1000
        require(abs(time.time() - start) < 10, "Время загрузки истекло.")
        deadline = time.monotonic() + 25
        seen = {}
        while time.monotonic() < deadline:
            for path in folder.iterdir():
                if path.suffix.lower() != ".xlsx" or path.name.startswith((".", "~")):
                    continue
                try:
                    stamp = path.lstat().st_ctime_ns
                    if stamp < int(start * 1e9) or seen.get(path) == stamp:
                        continue
                    check_name(path.name)
                    candidate = identity(path)
                    if not born_after(path, start):
                        seen[path] = stamp
                        continue
                    data = read_file(path)
                    text = office(data, "xlsx")
                    keys = set(TOKEN.findall(text))
                    if candidate != identity(path):
                        continue
                    seen[path] = stamp
                    if not keys.intersection(allowed):
                        continue
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    ParseError,
                    BadZipFile,
                    RuntimeError,
                    NotImplementedError,
                ):
                    continue
                require(keys <= allowed, "В таблице есть неизвестные метки.")
                return {
                    "name": path.name,
                    "identity": candidate,
                    "keys": sorted(keys),
                    "digest": hashlib.sha256(data).hexdigest(),
                }
            time.sleep(0.4)
        raise DocumentError(
            "Новый XLSX с метками текущей вкладки в Downloads не найден."
        )
    name = message["name"]
    check_name(name)
    path = folder / name
    data = read_file(path)
    require(hashlib.sha256(data).hexdigest() == message["digest"], "Файл изменился.")
    expected = message.get("identity")
    require(expected and identity(path) == expected, "Файл заменён другим процессом.")
    result, count = restore(data, message["pairs"])
    preview = office(data, "xlsx")
    return {
        "saved": publish(path, result, expected=expected).name,
        "count": count,
        "preview": preview,
    }
