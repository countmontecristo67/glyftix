"""Local evidence for two-part personal names, without a neural model."""

import re

from ..detectors.people import _PAIR
from ..morphology import name_pairs

_ROLE = re.compile(
    r"\b(?:куратор|автор|руководитель|исполнитель|ответственн(?:ый|ая)|"
    r"представитель|рецензент|проверил[аи]?|подписал[аи]?|утвердил[аи]?|"
    r"контакт(?:ное лицо| для [а-яё-]+)?|reviewer|signed by|approved by|"
    r"prepared by|author|contact person) *(?:[:=—–-] *|\r?\n *)$",
    re.IGNORECASE,
)
_VERB = re.compile(
    r" +(?:согласу[ею]т|согласовал[аи]?|подпишет|подписал[аи]?|"
    r"проверил[аи]?|отправил[аи]?|подтвердил[аи]?|approved|signed|reviewed)\b",
    re.IGNORECASE,
)
# Role fields are sometimes filled with departments or product names.
_TEAM = re.compile(
    r"\b(?:team|group|service|desk|support|project|product|design|department|"
    r"systems|solutions|company|office|software|test|new|inc|llc|ltd|"
    r"sales|manager|admin|user|name|engineer|marketing|finance|security|technical)\b",
    re.IGNORECASE,
)


def contextual_names(text):
    def role(start, end):
        return bool(
            _ROLE.search(text[max(0, start - 64) : start])
            or _VERB.match(text[end : end + 32])
        )

    yield from name_pairs(text, context=role)
    for m in _PAIR.finditer(text):
        start, end = m.start(1), m.end(2)
        if (
            role(start, end)
            and all(
                len(w) >= 2 and w[0].isupper() and not w.isupper() for w in m.groups()
            )
            and not _TEAM.search(text[start:end])
        ):
            yield start, end
