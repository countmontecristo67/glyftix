import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, assess, redact, scan
from .detectors.ner import NERError
from .risk import level


def main():
    parser = argparse.ArgumentParser(description="glyftix — локальная проверка текста")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "file", nargs="?", type=Path, help="файл UTF-8, по умолчанию stdin"
    )
    parser.add_argument(
        "--terms", type=Path, help="защищаемые фразы по одной на строку"
    )
    parser.add_argument(
        "--ner",
        action="store_true",
        help="включить локальную модель Slovnet для имён, мест и организаций",
    )
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--redact", action="store_true", help="вывести текст с заменами"
    )
    output.add_argument("--json", action="store_true", help="отчёт без содержимого")
    args = parser.parse_args()
    try:
        text = (
            args.file.read_bytes().decode("utf-8")
            if args.file
            else sys.stdin.buffer.read().decode("utf-8")
        )
        terms = (
            args.terms.read_text(encoding="utf-8-sig").splitlines()
            if args.terms
            else []
        )
    except (OSError, UnicodeError) as error:
        parser.error(f"Ошибка чтения данных ({type(error).__name__})")
    try:
        hits = scan(text, terms, ner=args.ner)
    except NERError as error:
        parser.error(str(error))
    if args.redact:
        sys.stdout.write(redact(text, hits))
        return 0
    result = assess(hits)
    if args.json:
        print(
            json.dumps(
                {
                    **asdict(result),
                    "ner": args.ner,
                    "count": len(hits),
                    "findings": [dict(asdict(h), risk=level(h).name) for h in hits],
                }
            )
        )
    else:
        print(f"glyftix  /  Найдено совпадений: {len(hits)}")
        print(f"Риск: {result.risk}  /  Рекомендация: {result.recommendation}")
        for hit in hits:
            print(
                f"  {hit.subtype or hit.kind:18} {level(hit).name:9} {hit.source:5} символы [{hit.start}, {hit.end})"
            )
    return int(bool(hits))


if __name__ == "__main__":
    sys.exit(main())
