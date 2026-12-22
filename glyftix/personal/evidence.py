"""Encrypt only matched spans, for the administrator of the signed profile."""

import base64
import json

from nacl.exceptions import CryptoError
from nacl.public import PrivateKey, PublicKey, SealedBox

from ..core import scan
from .policy import NAMES, require

ALLOWED = set(NAMES) - {"CREDENTIAL"}
MAX_SEALED = 60000


def seal(public, device, event, text, result):
    if not result["masked"] or result["action"] == "BLOCK":
        return None
    # Disabled credential rules must not let other matches capture a secret.
    if any(h.kind == "CREDENTIAL" for h in scan(text)):
        return None
    values = []
    cursor = 0
    for hit in result["findings"]:
        start, end = hit["start"], hit["end"]
        if start < cursor or hit["kind"] not in ALLOWED:
            return None
        values.append([hit["kind"], text[start:end]])
        cursor = end
    raw = json.dumps(
        [device, event, values], ensure_ascii=False, separators=(",", ":")
    ).encode()
    encrypted = SealedBox(PublicKey(bytes.fromhex(public))).encrypt(raw)
    payload = base64.b64encode(encrypted).decode()
    return payload if len(payload) <= MAX_SEALED else None


def reveal(secret, device, event, payload):
    try:
        box = SealedBox(PrivateKey(bytes.fromhex(secret)))
        source, identifier, values = json.loads(
            box.decrypt(base64.b64decode(payload, validate=True))
        )
        require(source == device and identifier == event)
        require(type(values) is list and 0 < len(values) <= 2000)
        require(
            all(
                kind in ALLOWED and type(value) is str and value
                for kind, value in values
            )
        )
        return values
    except (ValueError, TypeError, CryptoError, RecursionError) as exc:
        raise ValueError("Не удалось открыть данные события.") from exc
