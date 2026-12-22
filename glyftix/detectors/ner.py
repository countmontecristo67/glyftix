"""Optional local Slovnet inference on original, case-preserving text."""

from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

_TYPES = {"PER": "PERSON", "LOC": "LOCATION", "ORG": "ORGANIZATION"}


class NERError(RuntimeError):
    """The requested neural analysis could not complete."""


@lru_cache(maxsize=1)
def _load():
    from navec import Navec
    from slovnet import NER

    spec = find_spec("natasha")
    if spec is None or not spec.origin:
        raise ImportError("natasha")
    data = Path(spec.origin).parent / "data"
    model = NER.load(str(data / "model/slovnet_ner_news_v1.tar"))
    return model.navec(
        Navec.load(str(data / "emb/navec_news_v1_1B_250K_300d_100q.tar"))
    )


def entities(text):
    try:
        model = _load()
    except (ImportError, OSError, ValueError, RuntimeError, KeyError, EOFError):
        raise NERError(
            "Не удалось загрузить модель. Проверьте установку requirements-ner.txt по README."
        ) from None
    if not text.strip():
        return
    try:
        for span in model(text).spans:
            if span.type in _TYPES:
                yield _TYPES[span.type], span.start, span.stop
    except (ValueError, KeyError, IndexError, RuntimeError, StopIteration, TypeError):
        raise NERError("Сбой распознавания NER. Проверка не завершена.") from None
