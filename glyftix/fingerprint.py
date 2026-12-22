"""Salted word shingles. Keep offsets in the original text for masking."""

import hashlib
import re
import secrets
import unicodedata

WIDTH = 8


def windows(text, salt):
    tokens = list(re.finditer(r"[^\W_]+", text))
    words = [
        unicodedata.normalize("NFKC", token[0]).casefold().replace("ё", "е")
        for token in tokens
    ]
    for i in range(len(words) - WIDTH + 1):
        block = " ".join(words[i : i + WIDTH]).encode()
        digest = hashlib.sha256(salt + block).hexdigest()[:32]
        yield tokens[i].start(), tokens[i + WIDTH - 1].end(), digest


def build(text):
    salt = secrets.token_bytes(16)
    hashes = sorted({h for _, _, h in windows(text, salt)})
    if not hashes:
        raise ValueError("Для отпечатка нужно минимум восемь слов.")
    return {"salt": salt.hex(), "hashes": hashes}


def valid(value):
    def hex_id(s):
        return isinstance(s, str) and bool(re.fullmatch("[a-f0-9]{32}", s))

    return (
        isinstance(value, dict)
        and value.keys() == {"salt", "hashes"}
        and hex_id(value["salt"])
        and isinstance(value["hashes"], list)
        and 0 < len(value["hashes"]) <= 6000
        and all(map(hex_id, value["hashes"]))
    )


def matches(text, index):
    known = set(index["hashes"])
    start = end = None
    for a, b, h in windows(text, bytes.fromhex(index["salt"])):
        if h not in known:
            continue
        if start is None or a >= end:
            if start is not None:
                yield start, end
            start = a
        end = b
    if start is not None:
        yield start, end
