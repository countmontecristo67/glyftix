"""Recognize formatted identifiers in the visual normalization pass."""

import re
from ipaddress import ip_address

_MAC = re.compile(r"(?<![\w:])(?:[a-f0-9]{2}[:-]){5}[a-f0-9]{2}(?![\w:])")
_IP = re.compile(
    r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)|(?<![\w:])[a-f0-9:]{2,39}(?![\w:])"
)
# Normalization converts nonbreaking spaces to ASCII and U+2011 to U+2010.
_SEP = r"[ .\-‐–—−]{0,3}"
_PHONE = re.compile(
    rf"(?<![\w+])(?:(?:\+?7|8){_SEP}(?:\(\d{{3}}\)|\d{{3}})|\(9\d{{2}}\)|9\d{{2}})"
    rf"{_SEP}\d{{3}}{_SEP}\d{{2}}{_SEP}\d{{2}}(?!\w)"
)
_NANP = re.compile(
    rf"(?<![\w+])\+1{_SEP}(?:\([2-9]\d{{2}}\)|[2-9]\d{{2}})"
    rf"{_SEP}[2-9]\d{{2}}{_SEP}\d{{4}}(?!\w)"
)
_CARD = re.compile(r"(?<!\w)\d(?:[ -]?\d){12,18}(?!\w)")
_SNILS = re.compile(r"(?<!\w)\d{3}-\d{3}-\d{3}[ -]?\d{2}(?!\w)")


def digits(value):
    return [int(c) for c in value if c.isdecimal()]


def valid_inn(value):
    n = digits(value)
    if len(set(n)) < 2:
        return False

    def check(weights):
        return sum(a * b for a, b in zip(weights, n)) % 11 % 10

    if len(n) == 10:
        return check([2, 4, 10, 3, 5, 9, 4, 6, 8]) == n[-1]
    return (
        len(n) == 12
        and check([7, 2, 4, 10, 3, 5, 9, 4, 6, 8]) == n[-2]
        and check([3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8]) == n[-1]
    )


def valid_snils(value):
    n = digits(value)
    total = sum(a * b for a, b in zip(n, range(9, 0, -1)))
    return len(n) == 11 and len(set(n)) > 1 and total % 101 % 100 == n[-2] * 10 + n[-1]


def luhn(value):
    n = digits(value)
    if len(set(n)) < 2:
        return False
    total = sum(n[::-2])
    for digit in n[-2::-2]:
        total += 2 * digit - (9 if digit >= 5 else 0)
    return total % 10 == 0


def structured(view):
    for kind, pattern, check in (
        ("PHONE", _PHONE, None),
        ("PHONE", _NANP, None),
        ("MAC_ADDRESS", _MAC, None),
        ("BANK_CARD", _CARD, luhn),
        ("SNILS", _SNILS, valid_snils),
    ):
        for match in pattern.finditer(view):
            if check is None or check(match[0]):
                yield kind, *match.span()
    for match in _IP.finditer(view):
        value = match[0]
        if "." not in value and value.count(":") < 2:
            continue
        try:
            ip_address(value)
        except ValueError:
            continue
        yield "IP_ADDRESS", *match.span()


def international(view):
    """Only explicit international dialling prefixes, without inferred region."""
    if not re.search(r"\+[2-689]", view):
        return
    try:
        from phonenumbers import Leniency, PhoneNumberMatcher
    except ImportError as exc:
        raise RuntimeError(
            "Установите зависимости из requirements.txt для проверки международных номеров"
        ) from exc

    # Match each cell independently. Skipping an already merged match could
    # swallow a valid international number in one of the source cells.
    for cell in re.finditer(r"[^\t\r\n]+", view):
        if "+" not in cell[0]:
            continue
        for m in PhoneNumberMatcher(cell[0], None, leniency=Leniency.POSSIBLE):
            if (
                m.raw_string.startswith("+")
                and m.number.country_code not in (1, 7)
                and not (
                    m.start
                    and (cell[0][m.start - 1].isalnum() or cell[0][m.start - 1] in "_+")
                )
                and not (
                    m.end < len(cell[0])
                    and (cell[0][m.end].isalnum() or cell[0][m.end] == "_")
                )
                and 8 <= sum(c.isdecimal() for c in m.raw_string) <= 15
            ):
                yield cell.start() + m.start, cell.start() + m.end
