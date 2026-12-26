"""Frozen synthetic follow-up check. Do not feed these examples to training."""

from collections import Counter

from glyftix.personal.policy import default, evaluate

# Different labels, prose and layouts from the paired development checks.
# Compare the same number in separate messages, preserving punctuation.
FIELDS = (
    (
        "PASSPORT",
        "Реквизиты документа гражданина России",
        "Номер уведомления о готовности паспорта",
        "0006714825",
    ),
    (
        "PASSPORT",
        "Сведения из заграничного удостоверения личности",
        "№ записи на приём в МВД",
        "0002846179",
    ),
    (
        "SNILS",
        "Сведения о страховом номере",
        "Заявка на изменение сведений в СФР",
        "00025379064",
    ),
    (
        "SNILS",
        "Индивидуальный номер в системе пенсионного страхования",
        "Код справки о размере пенсии",
        "00031906528",
    ),
    (
        "INN",
        "Идентификатор для налогоплательщика",
        "Код подразделения ФНС",
        "000428915307",
    ),
    (
        "INN",
        "По регистрационному номеру в ФНС",
        "Номер почтового отправления ФНС",
        "000658194207",
    ),
    (
        "OMS",
        "Медицинский полис сотрудника",
        "Код обращения за медицинским полисом",
        "0004376518203957",
    ),
    (
        "OMS",
        "Номер полиса обязательного медицинского страхования",
        "Заявка в страховую компанию",
        "0002540863719245",
    ),
    (
        "BANK_CARD",
        "Реквизиты кредитной карточки",
        "Идентификатор операции по дебетовой карте",
        "0001258370642958",
    ),
    (
        "BANK_CARD",
        "Цифры на лицевой стороне Mastercard",
        "Идентификатор платежа MasterCard",
        "0003457086194528",
    ),
    (
        "BANK_ACCOUNT",
        "Перевод на зарплатный счёт работника",
        "Счёт за обслуживание техники",
        "00014950738610426385",
    ),
    (
        "BANK_ACCOUNT",
        "Зачислить на счёт в банке",
        "Номер транзакции по счёту в банке",
        "00042607395108426719",
    ),
)


def run():
    policy = dict(default(), contextEngine=True)
    total = Counter()
    for i, (kind, label, control, value) in enumerate(FIELDS):
        for positive, title in enumerate((control, label)):
            text = (
                f"📄 {title} — {value}.",
                f"{title}\n{value}",
                f"№\t{title}\tИтог\n✓\t{value}\tок",
            )[i % 3]
            r = evaluate(policy, text)
            total["sensitive" if positive else "controls"] += 1
            if positive:
                total["exact"] += r["masked"] == text.replace(value, "[" + kind + "]")
            else:
                total["alarms"] += bool(r["count"])
    return dict(total)


if __name__ == "__main__":
    print(run())
