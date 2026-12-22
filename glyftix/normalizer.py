import re
import unicodedata as ud
from functools import lru_cache

from .morphology import forms

_LOOKALIKE = str.maketrans("асеорхуктмівн", "aceopxyktmibh")
_LATIN = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        [
            "a",
            "b",
            "v",
            "g",
            "d",
            "e",
            "yo",
            "zh",
            "z",
            "i",
            "y",
            "k",
            "l",
            "m",
            "n",
            "o",
            "p",
            "r",
            "s",
            "t",
            "u",
            "f",
            "kh",
            "ts",
            "ch",
            "sh",
            "shch",
            "'",
            "y",
            "'",
            "e",
            "yu",
            "ya",
        ],
        strict=True,
    )
)


def _view(text: str, latin: bool = False) -> tuple[str, list[int]]:
    """Record the source index even when a character expands or disappears."""
    parts, offsets = [], []
    for i, char in enumerate(text):
        if ud.category(char) == "Cf":
            continue
        chunk = ud.normalize("NFKC", char).casefold()
        if latin:
            chunk = "".join(_LATIN.get(c, c) for c in chunk)
        else:
            chunk = chunk.translate(_LOOKALIKE)
        parts.append(chunk)
        offsets.extend([i] * len(chunk))
    return "".join(parts), offsets


@lru_cache(maxsize=2048)
def _phrase(term: str, latin: bool) -> str:
    """Combine word alternatives without enumerating every phrase permutation."""
    parts = []
    for token in re.findall(r"\w+|\s+|[^\w\s]+", term.casefold()):
        if token.isspace():
            parts.append(r"[^\S\r\n]+")
            continue
        variants = {_view(word, latin)[0] for word in forms(token)}
        escaped = [re.escape(v) for v in sorted(variants, key=len, reverse=True)]
        parts.append(
            "(?:" + "|".join(escaped) + ")" if len(escaped) > 1 else escaped[0]
        )
    return "".join(parts)
