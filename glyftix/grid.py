"""Find a dense run of aligned text rows on a light spreadsheet background."""

from bisect import bisect
from statistics import median

from PIL import Image

from .detectors.people import pairs, plausible
from .documents import MAX_TEXT, require


def runs(flags):
    start = None
    for i, flag in enumerate(flags):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            yield start, i
            start = None
    if start is not None:
        yield start, i + 1


def grid(image):
    w, h = image.size
    if w < 300 or h < 90:
        return
    gray = image.convert("L")
    ink = gray.point([int(v < 140) * 255 for v in range(256)])
    profile = ink.resize((1, h), Image.Resampling.BOX)
    groups = []
    for a, b in runs(v >= 3 for v in profile.tobytes()):
        if not 6 <= b - a <= 32:
            continue
        if (
            not groups
            or a - groups[-1][-1][1] > b - a
            or not 0.65 < (b - a) / (groups[-1][-1][1] - groups[-1][-1][0]) < 1.6
        ):
            groups.append([])
        groups[-1].append((a, b))
    rows = max(groups, key=len, default=[])
    if len(rows) < 5 or len(rows) > 250:
        return
    height = int(median(b - a for a, b in rows))
    band = ink.crop((0, rows[0][0], w, rows[-1][1]))
    columns = band.resize((w, 1), Image.Resampling.BOX)
    edges = (
        [0]
        + [
            (a + b) // 2
            for a, b in runs(v < 2 for v in columns.tobytes())
            if a and b < w and b - a >= height * 1.6
        ]
        + [w]
    )
    if not 3 <= len(edges) - 1 <= 32:
        return
    return rows, edges


def sheet(image, rows):
    w = image.width
    step = max(b - a for a, b in rows) + 10
    require(w * step * len(rows) <= 12000000, "Обрежьте изображение таблицы.")
    scale = 2 if w * step * len(rows) <= 3000000 else 1
    out = Image.new("L", (w, step * len(rows)), 255)
    gray = image.convert("L").point([min(255, round(v * 1.27)) for v in range(256)])
    for i, (a, b) in enumerate(rows):
        out.paste(gray.crop((0, a - 1, w, b + 1)), (0, step * i + 4))
    return (
        out.resize((w * scale, out.height * scale), Image.Resampling.BICUBIC),
        step * scale,
        scale,
    )


def vote(kind, value):
    if kind == "PERSON":
        return (0, len(value)) in pairs(value)
    if kind == "PHONE" and not (
        value.startswith("+")
        or "(" in value
        or sum(c.isdigit() for c in value) >= 10
        and "-" in value
    ):
        return False
    return plausible(kind, value)


def matches_mail(value, mail):
    words = value.casefold().split()
    local = mail.casefold().partition("@")[0]
    return (
        len(words) >= 2
        and plausible("PERSON", value)
        and all(len(w) > 1 and w in local for w in words)
    )


def project(image, geometry, ocr):
    """Infer contact columns by consensus. Keep uncertain cells mask-only."""

    rows, edges = geometry
    canvas, step, scale = sheet(image, rows)
    text, words = ocr(canvas)
    table = [[""] * (len(edges) - 1) for row in rows]
    for a, b, (x, y, right, bottom) in words:
        i = (y + bottom) // (2 * step)
        j = bisect(edges, (x + right) / (2 * scale)) - 1
        table[i][j] = (table[i][j] + " " + text[a:b]).strip()
    kinds = {}
    for j, col in enumerate(zip(*table)):
        for kind in ("EMAIL", "PHONE", "PERSON"):
            if sum(vote(kind, v) for v in col) >= len(rows) * 0.6:
                kinds[j] = kind
                break
    if not kinds:
        return
    # Match unfamiliar names to email local parts, never infer a name from
    # capitalization alone (e.g. "Product Design" in a department column).
    for k in [j for j in kinds if kinds[j] == "EMAIL"]:
        for j, col in enumerate(zip(*table)):
            if (
                sum(matches_mail(v, row[k]) for v, row in zip(col, table))
                >= len(rows) * 0.6
            ):
                kinds.setdefault(j, "PERSON")
    ink = image.convert("L").point([255 if v < 155 else 0 for v in range(256)])
    parts = []
    regions = []
    hints = []
    offset = 0
    for i, (y, bottom) in enumerate(rows):
        for j, value in enumerate(table[i]):
            if i or j:
                parts.append("\t" if j else "\n")
                offset += 1
            left, right = edges[j : j + 2]
            bbox = ink.crop((left, y, right, bottom)).getbbox()
            if not bbox:
                continue
            kind = kinds.get(j)
            if not value:
                if not kind:
                    continue
                value = "�"
            start = offset
            box = (
                max(left, left + bbox[0] - 2),
                max(0, y - 1),
                min(right, left + bbox[2] + 2),
                min(image.height, bottom + 1),
            )
            end = start + len(value)
            regions.append((start, end, box))
            if kind:
                hints.append((start, end, kind, plausible(kind, value)))
            parts.append(value)
            offset = end
    require(offset <= MAX_TEXT, "На изображении больше 12 000 символов.")
    return "".join(parts), regions, hints


def numeric_hints(text, regions):
    """Align payroll values and dates with nearby headers in a staff register."""
    import re

    from .detectors.labels import valid_date

    header = re.search(r"(?im)^.*\b(?:фио|сотрудник|employee)\b.*$", text)
    if not header:
        return []
    hints = []
    for label in re.finditer(
        r"(?i)\b(?:оклад|премия|salary|bonus|дата рождения|date of birth)\b", header[0]
    ):
        a, b = header.start() + label.start(), header.start() + label.end()
        boxes = [box for start, end, box in regions if a < end and start < b]
        if not boxes:
            continue
        x, y, _, bottom = boxes[0]
        height = max(bottom - y, 8)
        date = " " in label[0]
        kind = "BIRTH_DATE" if date else "PERSONAL_COMPENSATION"
        pattern = (
            r"(?<!\w)\d{1,2}[./-]\d{1,2}[./-]\d{4}(?!\w)"
            if date
            else r"(?<![\w.,])\d{1,9}(?: \d{3}){0,2}(?:[.,]\d{2})?(?!\w|[.,]\d)"
        )
        candidates = []
        positions = {s: box for s, e, box in regions}
        prev = bottom
        for match in re.compile(pattern).finditer(text, header.end()):
            box = positions.get(match.start())
            if not box or abs(box[0] - x) > 2 * height or box[1] < prev:
                continue
            if box[1] - prev > 5 * height:
                break
            if date and not valid_date(match[0]):
                continue
            candidates.append((*match.span(), kind, True))
            prev = box[3]
        if len(candidates) >= 2:
            hints.extend(candidates)
    return hints
