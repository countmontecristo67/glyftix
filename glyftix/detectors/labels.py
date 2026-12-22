import re
from datetime import datetime
from functools import lru_cache

from ..normalizer import _phrase
from .structured import valid_inn, valid_snils

_EMAIL = re.compile(
    r"(?<![\w.+%-])[\w.+%-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})*\.[a-zа-я]{2,63}(?![\w-])"
)
_VALUE = (
    r"""["']?\s*[:=]\s*"""
    r"""(?P<value>"(?:\\[^\n]|[^"\\\n])*"?|'(?:\\[^\n]|[^'\\\n])*'?|[^\s,;"']+)"""
)
_TEMPLATE = re.compile(
    r"(?:<(?:your_)?(?:api_key|password|token|secret)>|\$\{[a-z_]\w*\})[.]?"
)
_BEARER = re.compile(r"(?<!\w)bearer[ \t]+(?P<value>[a-z0-9._~+/-]+=*)(?=$|[\s\"',;])")
_OTP = re.compile(
    r"(?<!\w)(?:otp|одноразовый[ \t]+код|код[ \t]+подтверждения)"
    r"(?:[ \t]+для[ \t]+(?:входа|авторизации))?[ \t]*[:=—–-]?[ \t]*(?P<value>\d{4,8})(?![\w-])",
    re.IGNORECASE,
)
_ACCESS_CODE = re.compile(
    r"(?<!\w)(?:секретный +код|код +доступа|код +из +смс|смс[- ]код)"
    r" *[:=—–-]?[ |\[]{0,5}([а-яёa-z0-9][а-яёa-z0-9-]{3,31})(?![\w-])",
    re.IGNORECASE,
)
_PROSE_PASSWORD = re.compile(
    r"(?<!\w)пароль(?:[ \t]+[а-яё]{1,24}){0,5}[ \t]+[—–-][ \t]+"
    r"(?P<value>[^\s,;]{6,})",
    re.IGNORECASE,
)


def contextual(text):
    for match in _ACCESS_CODE.finditer(text):
        if any(c.isdecimal() for c in match[1]):
            yield (
                "CREDENTIAL",
                *match.span(1),
                "ONE_TIME_CODE" if match[1].isdecimal() else "TOKEN",
            )
    for match in _OTP.finditer(text):
        yield "CREDENTIAL", *match.span("value"), "ONE_TIME_CODE"
    for match in _PROSE_PASSWORD.finditer(text):
        value = match["value"]
        if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
            a, b = match.span("value")
            # A final period followed by prose normally ends the sentence.
            if value.endswith(".") and re.match(r"[ \t]+[А-ЯЁA-Z]", text[b:]):
                b -= 1
            yield "CREDENTIAL", a, b, "PASSWORD"


def valid_date(value):
    try:
        datetime.strptime(value.replace("/", ".").replace("-", "."), "%d.%m.%Y")
        return True
    except ValueError:
        return False


_CREDENTIALS = {
    "PASSWORD": ("password", "passwd", "пароль", "parol"),
    "API_KEY": ("api_key", "api-key", "apikey", "api key", "ключ API"),
    "TOKEN": ("token", "токен", "secret"),
}
# The normalized numero sign is "no". Keep field separators on one line.
_SEP = r"(?!\w)[ \t]*(?:[:=][ \t]*)?(?:(?:no|#)[ \t]*)?"
_FIELDS = (
    ("ORDER_ID", ("номер заказа",), r"\d+(?:-\d+)*", None),
    ("CONTRACT_ID", ("номер договора", "договор"), r"[\w/-]{0,20}\d[\w/-]{0,30}", None),
    ("INN", ("ИНН",), r"\d{10}(?:\d{2})?", valid_inn),
    ("SNILS", ("СНИЛС",), r"\d{3}-?\d{3}-?\d{3}[ -]?\d{2}", valid_snils),
    ("PASSPORT", ("паспорт", "номер паспорта"), r"\d{2} ?\d{2} ?\d{6}", None),
    (
        "BANK_ACCOUNT",
        (
            "банковский счет",
            "счет",
            "р/с",
            "счет поставщика",
            "счет получателя",
            "счет клиента",
            "счет организации",
        ),
        r"\d{20}",
        None,
    ),
    ("BIRTH_DATE", ("дата рождения",), r"\d{1,2}[./-]\d{1,2}[./-]\d{4}", valid_date),
)
# Free-text fields require explicit delimiters. Stop at a line or semicolon.
_TEXT = (
    ("PERSON", ("ФИО", "Ф.И.О.", "полное имя")),
    ("ADDRESS", ("адрес проживания", "домашний адрес", "адрес регистрации")),
    ("CORPORATE_SECRET", ("коммерческая тайна", "корпоративная тайна")),
)


@lru_cache(maxsize=2)
def _rules(latin):
    def prefix(names, *, credential=False):
        # Permit a variable prefix ending in an underscore, e.g. DB_PASSWORD.
        boundary = r"(?<![^\W_])" if credential else r"(?<!\w)"
        return boundary + "(?:" + "|".join(_phrase(n, latin) for n in names) + ")"

    rules = [("CREDENTIAL", _BEARER, None, "TOKEN")]
    for subtype, labels in _CREDENTIALS.items():
        pattern = prefix(labels, credential=True) + _VALUE
        rules.append(("CREDENTIAL", re.compile(pattern), None, subtype))
    for kind, labels, value, check in _FIELDS:
        pattern = prefix(labels) + _SEP + "(?P<value>" + value + r")(?![\w-])"
        rules.append((kind, re.compile(pattern), check, None))
    # Short CRM labels still need a number or a postal address, not prose.
    order = prefix(("заказ",)) + _SEP + r"(?P<value>\d{5,}(?:-\d+)*)(?![\w-])"
    rules.append(("ORDER_ID", re.compile(order), None, None))
    address = (
        prefix(("адрес", "адрес доставки"))
        + r"[ \t]*[:=][ \t]*"
        + r"(?P<value>(?:"
        + "|".join(_phrase(v, latin) for v in ("г", "ул", "город", "улица"))
        + r")(?:\.|[ \t])[^;\r\n]+)"
    )
    rules.append(("ADDRESS", re.compile(address), None, None))
    for kind, labels in _TEXT:
        pattern = prefix(labels) + r"[ \t]*[:=][ \t]*(?P<value>[^;\r\n]+)"
        rules.append((kind, re.compile(pattern), None, None))
    return rules


def labelled(view, latin):
    for kind, rule, check, subtype in _rules(latin):
        for match in rule.finditer(view):
            value = match["value"]
            # A second scan of an already masked field must be stable.
            if kind in {"PERSON", "ADDRESS"} and value.strip() == f"[{kind.lower()}]":
                continue
            if check and not check(value):
                continue
            a, b = match.span("value")
            if kind == "CREDENTIAL":
                if _TEMPLATE.fullmatch(value):
                    continue
                # Preserve JSON delimiters and quotes around environment values.
                if (
                    len(value) > 2
                    and value[0] == value[-1] == '"'
                    and (
                        re.search(r'"\s*:\s*$', view[match.start() : a])
                        or (match.start() > 0 and view[match.start() - 1] == "_")
                    )
                ):
                    a += 1
                    b -= 1
            yield kind, a, b, subtype
