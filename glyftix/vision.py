"""Redact OCR word rectangles on a fresh raster, without returning OCR text."""

import base64
import io
import re
from bisect import bisect
from statistics import median

from PIL import ImageDraw

from .core import scan
from .documents import (
    MAX_BYTES,
    MAX_TEXT,
    DocumentError,
    image_copy,
    recognize,
    require,
)
from .grid import grid, numeric_hints, project
from .personal.policy import REVERSIBLE, evaluate
from .risk import _ACTION, Risk
from .vision_columns import aligned_hints


class WordRegions(list):
    """Keep OCR quality local to each raster, keyed by original rectangles."""

    def __init__(self):
        super().__init__()
        self.confidence = {}


def layout(tsv, size, geometry=None, *, masks=()):
    width, height = size
    parts = []
    regions = WordRegions()
    previous = None
    column = None
    offset = 0
    for line in tsv.splitlines()[1:]:
        cols = line.split("\t", 11)
        if cols[0] != "5":
            continue
        require(len(cols) == 12, "Не удалось проверить координаты OCR.")
        word = cols[11].strip()
        if not word:
            continue
        x, y, w, h = map(int, cols[6:10])
        require(
            0 <= x < x + w <= width and 0 <= y < y + h <= height,
            "Некорректная область OCR.",
        )
        key = cols[1:5]
        current = None
        if geometry:
            rows, edges = geometry
            if rows[0][0] <= y + h / 2 < rows[-1][1]:
                current = bisect(edges, x + w / 2)
        if parts:
            # A wide horizontal gutter separates values in neighboring cells.
            last = regions[-1][2]
            # A second pass sometimes reads a filled rectangle as a word.
            # Keep that artifact separate from a distant status or name.
            gutter = x - last[2] > 2 * max(h, last[3] - last[1]) and (
                (word[0].isdecimal() and parts[-1][-1].isdecimal())
                or any(
                    left <= (last[0] + last[2]) / 2 <= right
                    and top <= (last[1] + last[3]) / 2 <= bottom
                    for left, top, right, bottom in masks
                )
            )
            parts.append(
                "\n"
                if previous != key
                else "\t"
                if column != current or gutter
                else " "
            )
            offset += 1
        column = current
        previous = key
        parts.append(word)
        regions.append((offset, offset + len(word), (x, y, x + w, y + h)))
        try:
            regions.confidence[regions[-1][2]] = float(cols[10])
        except ValueError:
            pass
        offset += len(word)
        require(offset <= MAX_TEXT, "На изображении больше 12 000 символов.")
    return "".join(parts), regions


def raster(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def rectangles(result, regions, cells=()):
    for hit in result["findings"]:
        boxes = [box for a, b, box in regions if a < hit["end"] and b > hit["start"]]
        require(boxes, "Не удалось определить область замены.")
        for x, y, right, bottom in boxes:
            if (x, y, right, bottom) in cells:
                yield x, y, right - 1, bottom - 1
                continue
            pad = max(4, (bottom - y) // 5)
            yield (x - pad, y - pad, right + pad, bottom + pad)


def printed_names(text):
    names = list(
        re.finditer(
            r"(?im)^[ \t]*(фамилия|имя|отчество)[ \t:—-]+([а-яё]{2,30}(?:-[а-яё]{2,30})?)\b",
            text,
        )
    )
    if len({m[1].lower() for m in names}) >= 2:
        yield from names


def verified_name_spans(text, regions):
    """Only trust complete labelled lines with a high-quality OCR value."""
    quality = getattr(regions, "confidence", {})
    words = {(start, end): quality.get(box, -1) for start, end, box in regions}
    for match in printed_names(text):
        span = match.span(2)
        if not 80 <= words.get(span, -1) <= 100:
            continue
        if text[match.end() :].partition("\n")[0].strip():
            continue
        yield span


def name_box(boxes):
    """Use one label across adjacent parts of a single name on one line."""
    anchor = max(boxes, key=lambda box: box[2] - box[0])
    x, y, right, bottom = boxes[0]
    for left, top, end, base in boxes[1:]:
        if not (0 <= left - right <= bottom - y and top < bottom and base > y):
            return anchor
        y, right, bottom = min(y, top), end, max(bottom, base)
    return x, y, right, bottom


def label_fields(text, regions, result):
    """Only original, unambiguous spans may enter the isolated tab vault."""
    if not result["count"] or result["action"] == "BLOCK":
        return []
    hits = result["findings"]
    # A disabled secret detector must not let an overlapping email become reversible.
    protected = [h for h in scan(text) if h.kind not in REVERSIBLE]
    verified = set(verified_name_spans(text, regions))
    fields = []
    unique = set()
    for hit in hits:
        a, b, kind = hit["start"], hit["end"], hit["kind"]
        if (
            hit.get("non_reversible")
            or kind not in REVERSIBLE
            or any(a < h.end and h.start < b for h in protected)
        ):
            continue
        if any(
            other is not hit and a < other["end"] and other["start"] < b
            for other in hits
        ):
            continue
        value = text[a:b]
        if any(sep in value for sep in ("\t", "\n", "\r")):
            continue
        if hit["source"] == "uncertain" and not (
            kind == "PERSON" and (a, b) in verified
        ):
            continue
        if hit["source"] == "ner" and sum(c.isalpha() for c in value) < 3:
            continue
        # Keep the label inside the corresponding word or adjacent name parts.
        boxes = [box for start, end, box in regions if a < end and start < b]
        if boxes:
            if len(unique) >= 100 and (kind, value) not in unique:
                continue
            unique.add((kind, value))
            fields.append(
                {
                    "kind": kind,
                    "value": value,
                    "box": name_box(boxes)
                    if kind == "PERSON"
                    else max(boxes, key=lambda box: box[2] - box[0]),
                }
            )

    return fields


def intersects(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def document_hints(text):
    """Recognize printed form fields and a damaged PAN without guessing digits."""
    for m in printed_names(text):
        yield *m.span(2), "PERSON", False

    # A slash may be part of a damaged OCR token. Require card layout,
    # an expiry and a banking cue, never interpret a random slash as a digit.
    if not re.search(r"(?i)\b(?:\w*банк|bank|visa|mastercard|мир|valid thru)\b", text):
        return
    expiry = re.compile(r"(?<!\d)(?:0[1-9]|1[0-2])\s*/\s*\d{2}(?!\d)")
    group = r"[0-9ОоOoIl|/]{4,5}"
    for m in re.finditer(rf"(?m)^[ ]*({group}(?: +{group}){{3}})[ ]*$", text):
        if not 14 <= sum(ch.isdecimal() for ch in m[1]) <= 16:
            continue
        date = expiry.search(text, m.end(), m.end() + 90)
        if not date:
            continue
        yield *m.span(1), "BANK_CARD", False
        yield *date.span(), "BANK_CARD", False
        holder = re.compile(
            r"(?m)^([A-ZА-ЯЁ]{2,25}(?: +[A-ZА-ЯЁ]{2,25}){1,2})\b"
        ).search(text, date.end(), date.end() + 100)
        if holder and not re.search(
            r"\b(?:VALID|THRU|BANK|VISA|MASTER|DEBIT|CREDIT|CARD)\b", holder[1]
        ):
            yield *holder.span(1), "PERSON", False


def image_hints(text, regions):
    return [*numeric_hints(text, regions), *document_hints(text)]


def block_message(result, policy):
    names = set(result.get("names", []))
    reasons = [
        r["name"]
        for r in policy["rules"]
        if r["enabled"]
        and r["action"] == "BLOCK"
        and r["name"] in names
        and r["type"] in ("builtin", "all")
    ]
    if "Превышен порог риска" in names:
        reasons.append("Превышен порог риска")
    return "Изображение заблокировано политикой." + (
        " " + ". ".join(reasons[:3]) + "." if reasons else ""
    )


def retry_label(image, head):
    from PIL import Image, ImageOps

    pad = 6
    box = (
        max(0, head.left - pad),
        max(0, head.top - pad),
        min(image.width, head.right + pad),
        min(image.height, head.bottom + pad),
    )
    crop = image.crop(box).convert("L")
    if median(crop.tobytes()) < 128:
        crop = ImageOps.invert(crop)
    crop = ImageOps.autocontrast(crop)
    crop = crop.resize((crop.width * 3, crop.height * 3), Image.Resampling.BICUBIC)
    return recognize(raster(crop), languages="rus").strip()


def prepare(encoded, snapshot, journal, site, *, reversible=False):
    try:
        data = base64.b64decode(encoded, validate=True)
        require(0 < len(data) <= MAX_BYTES, "Нужно изображение до 4 МБ.")
        copy = image_copy(data)
        png = raster(copy)
        policy = snapshot["policy"]
        geometry = grid(copy)
        text, regions = layout(recognize(png, boxes=True), copy.size, geometry)
        cells = set()
        columns = list(
            aligned_hints(
                text,
                regions,
                policy.get("contextEngine", False),
                lambda head: retry_label(copy, head),
            )
        )
        hints = [*image_hints(text, regions), *columns] or None
        protected = [
            box
            for a, b, box in regions
            if any(
                kind not in REVERSIBLE and a < end and start < b
                for start, end, kind, _ in columns
            )
        ]
        original_result = None
        if geometry:

            def read(canvas):
                return layout(
                    recognize(raster(canvas), boxes=True, languages="eng+rus"),
                    canvas.size,
                )

            sheet = project(copy, geometry, read)
            if sheet:
                rows, _ = geometry
                # Preserve policy decisions on the original OCR even if the
                # enlarged pass misreads a protected term or an identifier.
                original_result = evaluate(
                    policy, text, ocr=True, regions=regions, grid_hits=hints
                )
                original_regions = regions
                original = text
                outside = [
                    (a, b, box)
                    for a, b, box in regions
                    if not rows[0][0] <= (box[1] + box[3]) / 2 < rows[-1][1]
                ]
                text, regions, hints = sheet
                cells = {box for a, b, box in regions}
                for a, b, box in outside:
                    start = len(text) + 1
                    text += ("\n" if a and original[a - 1] == "\n" else " ") + original[
                        a:b
                    ]
                    regions.append((start, len(text), box))
                require(len(text) <= MAX_TEXT, "На изображении больше 12 000 символов.")
        require(text, "Текст не распознан. Изображение не прикреплено.")
        result = evaluate(policy, text, ocr=True, regions=regions, grid_hits=hints)
        fields = label_fields(text, regions, result) if reversible else []
        if protected:
            fields = [
                f
                for f in fields
                if not any(intersects(f["box"], box) for box in protected)
            ]
        summary = dict(result, findings=list(result["findings"]))
        masks = set()
        if original_result:
            if original_result["action"] == "BLOCK":
                result = summary = original_result
            else:
                covered = list(rectangles(result, regions, cells))
                extra = [
                    h
                    for h in original_result["findings"]
                    if h["source"] != "ner"
                    and any(
                        not any(intersects(box, mask) for mask in covered)
                        for a, b, box in original_regions
                        if a < h["end"] and b > h["start"]
                    )
                ]
                if extra:
                    masks.update(rectangles({"findings": extra}, original_regions))
                    summary["findings"].extend(extra)
                    summary["count"] += len(extra)
                    summary["action"] = max(
                        summary["action"], original_result["action"], key=_ACTION.index
                    )
                    summary["risk"] = max(
                        summary["risk"], original_result["risk"], key=Risk.__getitem__
                    )
                    fields = [
                        f
                        for f in fields
                        if not any(intersects(f["box"], box) for box in masks)
                    ]
        error = None
        # A black rectangle can change segmentation and look like letters.
        # Repaint on the already sanitized raster, never restore original pixels.
        for fill in ("black", "white", "white"):
            if result["action"] == "BLOCK" or not result["count"] and not masks:
                break
            masks.update(rectangles(result, regions, cells))
            draw = ImageDraw.Draw(copy)
            for box in masks:
                draw.rectangle(box, fill="white" if cells else fill)
            updated = raster(copy)
            if updated == png:
                break
            png = updated
            text, regions = layout(
                recognize(png, boxes=True), copy.size, geometry, masks=masks
            )
            if not text:
                result = {"count": 0, "action": "ALLOW"}
                break
            result = evaluate(
                policy,
                text,
                ocr=True,
                regions=regions,
                grid_hits=image_hints(text, regions) or (() if cells else None),
            )
            if not result["count"]:
                break
            summary["findings"].extend(result["findings"])
            summary["count"] += result["count"]
            summary["risk"] = max(summary["risk"], result["risk"], key=Risk.__getitem__)
            summary["action"] = max(
                summary["action"], result["action"], key=_ACTION.index
            )
            require(
                summary["count"] <= 2000,
                "Слишком много совпадений. Обрежьте изображение.",
            )
        if result["action"] == "BLOCK":
            error = block_message(result, policy)
        elif result["count"]:
            error = (
                "После повторной обработки остались совпадения. Загрузка остановлена."
            )
        elif len(png) > MAX_BYTES:
            error = "Копия больше 4 МиБ. Обрежьте изображение."
        event = None
        if journal and summary["count"]:
            event = journal.record(site, snapshot["version"], summary, channel="image")
            if error:
                journal.mark(site, event, "stopped")
        if error:
            return {"error": error}
        return {
            **({"fields": fields} if reversible else {}),
            "encoded": base64.b64encode(png).decode(),
            "count": summary["count"],
            "event": event,
            "version": snapshot["version"],
        }
    except DocumentError as exc:
        return {"error": str(exc)}
    except Exception:  # noqa: BLE001 - decoder errors can include private data
        return {"error": "Не удалось проверить изображение. Загрузка остановлена."}
