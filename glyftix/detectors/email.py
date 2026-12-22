"""Bracketed mail separators, without rewriting the surrounding text."""

import re


def marker(words):
    return (
        r"[ \t]{0,4}(?:\["
        + words
        + r"\]|\("
        + words
        + r"\)|\{"
        + words
        + r"\})[ \t]{0,4}"
    )


_AT = marker(r"(?:at|собака)")
_DOT = marker(r"(?:dot|точка)")
_OBF = re.compile(
    rf"(?<![\w.+%-])[\w+%-][\w.+%-]{{0,63}}(?:@|{_AT})"
    rf"[\w-]{{1,63}}(?:(?:\.|{_DOT})[\w-]{{1,63}}){{0,8}}"
    rf"(?:\.|{_DOT})[a-zа-яё]{{2,63}}(?![\w-])",
    re.IGNORECASE,
)


def disguised_emails(text):
    if any(c in text for c in "[({"):
        for match in _OBF.finditer(text):
            if any(c in match[0] for c in "[({"):
                yield match.span()
