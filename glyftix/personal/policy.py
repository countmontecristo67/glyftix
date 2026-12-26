"""One policy format for the editor, preview and workstation."""

import re
from dataclasses import asdict, replace

import re2

from .. import fingerprint
from ..core import Finding, context_findings, redact, scan
from ..detectors.business import disclosures
from ..detectors.context import compensation, sensitive_phrases
from ..risk import _ACTION, _LEVELS, Risk, score_rules

CONTEXT_NAMES = {
    "HEALTH_INFO": "Сведения о здоровье",
    "PERSONAL_COMPENSATION": "Индивидуальные выплаты",
    "PROPRIETARY_LOGIC": "Внутренние методики",
}
NUMERIC_NAMES = {
    "OMS": "Полисы ОМС",
    "MEDICAL_RECORD": "Номера медицинских карт",
    "REGISTRATION_ID": "ОГРН, ОГРНИП и КПП",
}
NAMES = {
    **NUMERIC_NAMES,
    **CONTEXT_NAMES,
    "EMAIL": "Электронная почта",
    "PHONE": "Номера телефонов",
    "PERSON": "Имена и фамилии",
    "PASSPORT": "Паспортные данные",
    "INN": "ИНН",
    "SNILS": "СНИЛС",
    "ADDRESS": "Адреса проживания",
    "BIRTH_DATE": "Даты рождения",
    "CREDENTIAL": "Пароли, токены и API-ключи",
    "BANK_CARD": "Банковские карты",
    "BANK_ACCOUNT": "Банковские счета",
    "ORDER_ID": "Номера заказов",
    "CONTRACT_ID": "Номера договоров",
    "CORPORATE_SECRET": "Коммерческая тайна",
    "IP_ADDRESS": "IP-адреса",
    "MAC_ADDRESS": "MAC-адреса",
    "LOCATION": "Географические названия",
    "ORGANIZATION": "Организации",
}


def rule(key, name, rank, kind="builtin", value=""):
    return {
        "id": key,
        "name": name,
        "risk": rank.name,
        "action": _ACTION[rank],
        "enabled": True,
        "type": kind,
        "value": value,
        "exceptions": [],
    }


def default():
    levels = {k: r for r, keys in _LEVELS.items() for k in keys}
    items = [rule(k, v, levels[k]) for k, v in NAMES.items()]
    for key in ["PHONE", "EMAIL", "PASSPORT", "SNILS", "BANK_CARD", "BANK_ACCOUNT"]:
        rank = Risk.HIGH if key in {"PHONE", "EMAIL"} else Risk.CRITICAL
        items.append(
            rule(
                "PAIR_" + key,
                "Имя + " + NAMES[key].lower(),
                rank,
                "all",
                ["PERSON", key],
            )
        )
    return {
        "name": "Основная политика",
        "ner": False,
        "rules": items,
        "context": False,
        "thresholds": [50, 90],
    }


def require(condition, message="Проверьте структуру профиля"):
    if not condition:
        raise ValueError(message)


def pattern(value):
    opts = re2.Options()
    opts.log_errors = False
    try:
        compiled = re2.compile(value, options=opts)
    except re2.error:
        raise ValueError(
            "Ошибка в регулярном выражении. Используйте синтаксис RE2."
        ) from None
    require(not compiled.search(""), "Шаблон не должен совпадать с пустой строкой")
    return compiled


def validate(p):
    require(
        type(p) is dict
        and {"name", "ner", "rules"}
        <= p.keys()
        <= {
            "name",
            "ner",
            "rules",
            "context",
            "thresholds",
            "evidenceKey",
            "contextEngine",
        }
    )
    if "evidenceKey" in p:
        require(
            isinstance(p["evidenceKey"], str)
            and re.fullmatch("[a-f0-9]{64}", p["evidenceKey"])
        )
    require(type(p.get("context", False)) is bool)
    require(type(p.get("contextEngine", False)) is bool)
    limits = p.get("thresholds")
    require(
        limits is None
        or (
            type(limits) is list
            and len(limits) == 2
            and all(type(v) is int for v in limits)
            and 1 <= limits[0] < limits[1] <= 100
        ),
        "Пороги маскирования и блокировки должны идти по возрастанию от 1 до 100",
    )
    require(
        type(p["name"]) is str
        and 0 < len(p["name"].strip()) <= 64
        and type(p["ner"]) is bool
    )
    require(type(p["rules"]) is list and len(p["rules"]) <= 100)
    keys = set()
    for r in p["rules"]:
        require(
            type(r) is dict
            and r.keys()
            == {
                "id",
                "name",
                "enabled",
                "type",
                "value",
                "exceptions",
                "action",
                "risk",
            }
        )
        k = r["id"]
        require(
            type(k) is str and re.fullmatch("[A-Z][A-Z0-9_]{0,47}", k) and k not in keys
        )
        keys.add(k)
        require(
            type(r["name"]) is str and 0 < len(r["name"].strip()) <= 80,
            "Укажите название правила",
        )
        require(r["action"] in _ACTION[1:] and r["risk"] in [v.name for v in Risk if v])
        require(type(r["enabled"]) is bool)
        ex = r["exceptions"]
        require(
            type(ex) is list
            and len(ex) <= 100
            and all(type(v) is str and 0 < len(v) <= 200 for v in ex)
        )
        t, v = r["type"], r["value"]
        if t == "builtin":
            require(k in NAMES and v == "")
        elif t == "fingerprint":
            require(
                k.startswith("USR_") and not ex and fingerprint.valid(v),
                "Некорректный отпечаток документа",
            )
        elif t == "all":
            require(
                type(v) is list
                and 2 <= len(v) <= len(NAMES)
                and all(type(x) is str for x in v)
                and len(set(v)) == len(v)
                and not ex,
                "Выберите минимум два разных правила",
            )
        else:
            require(k.startswith("USR_"))
            require(type(v) is str and v.strip(), "Укажите шаблон или список фраз")
            if t == "regex":
                require(len(v) <= 500, "Максимум 500 символов в шаблоне")
                pattern(v)
            else:
                require(
                    t == "dictionary"
                    and len(v.splitlines()) <= 100
                    and all(len(w) <= 100 for w in v.splitlines()),
                    "До 100 фраз по 100 символов",
                )
    basic = {r["id"] for r in p["rules"] if r["type"] != "all"}
    builtins = {r["id"] for r in p["rules"] if r["type"] == "builtin"}
    base = set(NAMES) - NUMERIC_NAMES.keys()
    require(
        builtins
        in (
            set(NAMES),
            set(NAMES) - CONTEXT_NAMES.keys(),
            base,
            base - CONTEXT_NAMES.keys(),
        )
    )
    for r in p["rules"]:
        if r["type"] == "all":
            require(set(r["value"]) <= basic, "Проверьте ссылки в сочетаниях правил")
    return p


REVERSIBLE = {
    "PERSON",
    "EMAIL",
    "PHONE",
    "ADDRESS",
    "ORDER_ID",
    "CONTRACT_ID",
    "LOCATION",
    "ORGANIZATION",
}
ALIAS = re.compile(
    r"\[(?:PERSON|EMAIL|PHONE|ADDRESS|ORDER_ID|CONTRACT_ID|LOCATION|ORGANIZATION)_[1-9][0-9]{0,2}_[a-z]{12}\]"
)


def with_numeric_rules(p):
    if any(r["id"] in NUMERIC_NAMES for r in p["rules"]):
        return p
    extra = [rule(k, v, Risk.HIGH) for k, v in NUMERIC_NAMES.items()]
    return dict(p, rules=p["rules"] + extra)


def resolve_insurance(hits, rules, matched, thresholds, explanations):
    """Prefer a labelled policy number to a Luhn coincidence on the same span."""
    insurance, card = rules["OMS"], rules["BANK_CARD"]
    if (
        insurance["action"] not in ("MASK", "BLOCK")
        or card["action"] == "BLOCK"
        or Risk[insurance["risk"]] < Risk[card["risk"]]
        or any(r["type"] == "all" and "BANK_CARD" in r["value"] for r in matched)
    ):
        return hits, matched
    policies = {(h.start, h.end): h for h in hits if h.kind == "OMS"}
    conflicts = {
        h for h in hits if h.kind == "BANK_CARD" and (h.start, h.end) in policies
    }
    if not conflicts:
        return hits, matched
    remaining = hits - conflicts
    reduced = (
        matched
        if any(h.kind == "BANK_CARD" for h in remaining)
        else [r for r in matched if r["id"] != "BANK_CARD"]
    )
    if any(
        score_rules(reduced) < limit <= score_rules(matched)
        for limit in thresholds or ()
    ):
        return hits, matched
    for card_hit in conflicts:
        h = policies[card_hit.start, card_hit.end]
        explanations[h] = (*explanations.get(h, ()), "insurance")
    return remaining, reduced


def evaluate(
    p, text, *, aliases=(), grid_hits=None, ocr=False, regions=(), experiment_model=None
):
    validate(p)
    require(type(text) is str and len(text) <= 12000, "До 12 000 символов за проверку")
    rules = {r["id"]: r for r in with_numeric_rules(p)["rules"] if r["enabled"]}
    hits = set()
    # Ignore only model noise inside a token issued for this chat, or a
    # labelled field that consists of exactly that same typed token.
    known = {
        token for token in aliases if isinstance(token, str) and ALIAS.fullmatch(token)
    }
    spans = [m.span() for m in ALIAS.finditer(text) if m[0] in known] if known else []

    def add(h):
        r = rules.get(h.kind)
        if r and h.end > h.start and text[h.start : h.end] not in r["exceptions"]:
            hits.add(h)
            require(len(hits) <= 2000, "Слишком много совпадений, разделите текст")

    baseline = scan(text, ner=p["ner"], ner_spans=spans, ocr=ocr)
    extra = []
    explanations = {}
    if p.get("contextEngine"):
        extra = context_findings(
            text,
            baseline,
            regions=regions,
            ocr=ocr,
            model=experiment_model,
            explanations=explanations,
        )
        for h in extra:
            add(h)
    for h in baseline:
        # A model prediction crossing the gap between columns is ambiguous.
        # Always retain explicit blocking rules.
        if (
            grid_hits is not None
            and h.source == "ner"
            and "\t" in text[h.start : h.end]
            and rules.get(h.kind, {}).get("action") != "BLOCK"
        ):
            continue
        if (
            spans
            and h.source == "ner"
            and any(a <= h.start and h.end <= b for a, b in spans)
        ):
            continue
        if (
            spans
            and h.kind in {"ADDRESS", "PERSON"}
            and (h.start, h.end) in spans
            and text.startswith("[" + h.kind + "_", h.start)
        ):
            continue
        add(h)
    # Retain evidence before policy exclusions, including disabled document
    # rules. An overlapping contact must never turn it into a reversible value.
    protected = [
        (h.start, h.end) for h in (*baseline, *extra) if h.kind not in REVERSIBLE
    ]
    for start, end, kind, valid in grid_hits or ():
        if kind not in REVERSIBLE:
            protected.append((start, end))
        if kind == "PERSONAL_COMPENSATION":
            if not p.get("context"):
                continue
            if not any(r["id"] == kind for r in p["rules"]):
                kind = "CORPORATE_SECRET"
        if kind not in rules or text[start:end] in rules[kind]["exceptions"]:
            continue
        hits = {
            h
            for h in hits
            if not (
                (
                    h.kind == kind
                    or (
                        valid
                        and h.source == "ner"
                        and rules[h.kind]["action"] != "BLOCK"
                    )
                )
                and start <= h.start
                and h.end <= end
            )
        }
        add(Finding(start, end, kind, source="grid" if valid else "uncertain"))
    # Luhn can also match a printed OMS number or a prefix of a bank
    # account. Require the stronger labelled span to stay fully protected.
    if ocr and rules.get("BANK_CARD", {}).get("action") != "BLOCK":
        insurance = re.search(r"(?i)медицинск\w*\s+страхован", text) and not re.search(
            r"(?i)\b(?:карт\w*|visa|mastercard|\w*банк)\b", text
        )
        policies, accounts = set(), {}
        for h in hits:
            if rules[h.kind]["action"] not in ("MASK", "BLOCK"):
                continue
            prefix = text[max(0, h.start - 30) : h.start]
            if (
                h.kind == "OMS"
                and insurance
                and re.search(r"(?i)полиса\s+омс[ №:—-]*$", prefix)
            ):
                policies.add((h.start, h.end))
            if h.kind == "BANK_ACCOUNT" and re.search(
                r"(?i)номер\s+сч[её]та[ №:—-]*$", prefix
            ):
                accounts[h.start] = h.end
        hits = {
            h
            for h in hits
            if h.kind != "BANK_CARD"
            or ((h.start, h.end) not in policies and h.end >= accounts.get(h.start, 0))
        }
    reasons = []
    if p.get("context"):
        extended = any(
            r["id"] in CONTEXT_NAMES and r["type"] == "builtin" for r in p["rules"]
        )
        fields = [h for h in hits if h.kind == "CORPORATE_SECRET"]

        def context_hit(a, b, kind, reason):
            if any(h.kind == kind and h.start <= a and b <= h.end for h in fields):
                return
            hit = Finding(a, b, kind, source="context")
            add(hit)
            if hit in hits:
                fields.append(hit)
                if reason not in reasons:
                    reasons.append(reason)

        if extended:
            for a, b, kind, reason in sensitive_phrases(text):
                context_hit(a, b, kind, reason)
        for a, b, kind in disclosures(text):
            reason = "Внутренние финансовые показатели"
            if kind == "PERSONAL_COMPENSATION":
                reason = "Оплата труда"
                if extended:
                    a, b = compensation(text, a, b)
                else:
                    kind = "CORPORATE_SECRET"
            context_hit(a, b, kind, reason)
    for k, r in rules.items():
        if r["type"] == "regex":
            for m in pattern(r["value"]).finditer(text):
                add(Finding(*m.span(), k, source="regex"))
        elif r["type"] == "fingerprint":
            for a, b in fingerprint.matches(text, r["value"]):
                add(Finding(a, b, k, source="fingerprint"))
        elif r["type"] == "dictionary":
            for h in scan(text, r["value"].splitlines()):
                if h.kind == "TERM":
                    add(Finding(h.start, h.end, k, source="dictionary"))
    found = {h.kind for h in hits}
    matched = [
        r
        for k, r in rules.items()
        if k in found or (r["type"] == "all" and set(r["value"]) <= found)
    ]
    if p.get("contextEngine") and {"OMS", "BANK_CARD"} <= found:
        hits, matched = resolve_insurance(
            hits, rules, matched, p.get("thresholds"), explanations
        )
    if (
        p.get("contextEngine")
        and not ocr
        and not regions
        and len(hits) == 1
        and len(matched) == 1
        and matched[0]["id"] == "PASSPORT"
        and matched[0]["action"] != "BLOCK"
        and (not p.get("thresholds") or score_rules(matched) < p["thresholds"][1])
    ):
        from ..context_engine.features import standalone_reference

        if standalone_reference(text, next(iter(hits))):
            hits, matched = set(), []
    rank = max((Risk[r["risk"]] for r in matched), default=Risk.NONE)
    action = max((r["action"] for r in matched), key=_ACTION.index, default="ALLOW")
    score = score_rules(matched)
    if p.get("thresholds"):
        mask, block = p["thresholds"]
        floor = "BLOCK" if score >= block else "MASK" if score >= mask else "ALLOW"
        if _ACTION.index(floor) > _ACTION.index(action):
            action = floor
            reasons.append("Превышен порог риска")
    display_hits = [
        replace(
            h,
            kind="FINGERPRINT" if h.source == "fingerprint" else rules[h.kind]["name"],
        )
        if h.kind.startswith("USR_")
        else h
        for h in hits
    ]
    findings = []
    for h in sorted(hits):
        item = asdict(h)
        if h in explanations:
            item["basis"] = list(explanations[h])
        elif h.source == "context_engine" and h.kind == "PERSON":
            item["basis"] = ["name"]
        findings.append(item)
    if protected:
        for h in findings:
            if h["kind"] in REVERSIBLE and any(
                a < h["end"] and h["start"] < b for a, b in protected
            ):
                h["non_reversible"] = True
    return {
        "risk": rank.name,
        "score": score,
        "action": action,
        "count": len(hits),
        "names": [r["name"] for r in matched] + reasons,
        "masked": None if action == "BLOCK" else redact(text, display_hits),
        "findings": findings,
    }
