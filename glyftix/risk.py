"""Default policy for one message. Actions are recommendations only."""

from dataclasses import dataclass
from enum import IntEnum


class Risk(IntEnum):
    NONE = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


_LEVELS = {
    Risk.LOW: {"IP_ADDRESS", "MAC_ADDRESS", "LOCATION", "ORGANIZATION"},
    Risk.MEDIUM: {"PERSON", "EMAIL", "PHONE", "ORDER_ID", "CONTRACT_ID"},
    Risk.HIGH: {
        "OMS",
        "MEDICAL_RECORD",
        "REGISTRATION_ID",
        "PASSPORT",
        "SNILS",
        "INN",
        "BANK_ACCOUNT",
        "BANK_CARD",
        "ADDRESS",
        "BIRTH_DATE",
        "TERM",
    },
    Risk.CRITICAL: {
        "CREDENTIAL",
        "CORPORATE_SECRET",
        "HEALTH_INFO",
        "PERSONAL_COMPENSATION",
        "PROPRIETARY_LOGIC",
    },
}
_ACTION = ("ALLOW", "INFORM", "WARN", "MASK", "BLOCK")


@dataclass(frozen=True)
class Assessment:
    risk: str
    recommendation: str
    reason: str


def level(hit):
    return next(rank for rank, kinds in _LEVELS.items() if hit.kind in kinds)


def assess(findings):
    """Raise risk for identity combinations without assuming common ownership."""
    findings = list(findings)
    rank = max(map(level, findings), default=Risk.NONE)
    kinds = {hit.kind for hit in findings}
    reason = "MAX_CATEGORY" if kinds else "NO_MATCH"
    if "PERSON" in kinds:
        if kinds & {"PASSPORT", "SNILS", "BANK_ACCOUNT", "BANK_CARD"}:
            rank, reason = Risk.CRITICAL, "IDENTITY_AND_DOCUMENT"
        elif rank < Risk.HIGH and kinds & {"PHONE", "EMAIL"}:
            rank, reason = Risk.HIGH, "IDENTITY_AND_CONTACT"
    return Assessment(rank.name, _ACTION[rank], reason)


def score_rules(matched):
    """Ordinal policy points, not probability. Repetitions cannot inflate risk."""
    if not matched:
        return 0
    base = max((0, 15, 35, 65, 90)[Risk[r["risk"]]] for r in matched)
    distinct = {
        r["id"]
        for r in matched
        if r["type"] != "all" and Risk[r["risk"]] >= Risk.MEDIUM
    }
    if "CREDENTIAL" in distinct and base == 90:
        return 100
    return min(100 if base == 90 else 85, base + 15 * min(2, max(0, len(distinct) - 1)))
