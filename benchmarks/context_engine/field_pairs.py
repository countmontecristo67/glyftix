"""Frozen synthetic field pairs, separate from model training and tuning."""

from collections import Counter

from glyftix.personal.policy import default, evaluate

# Each source belongs to one layout. Both sides intentionally repeat the value.
RECORDS = (
    (
        "PASSPORT",
        "Взято из документа, удостоверяющего личность",
        "Трек почтового отправления с паспортом",
        "0001265361",
    ),
    (
        "SNILS",
        "Страховым номером сотрудника указан",
        "Код записи в приёмную ПФР",
        "00015437802",
    ),
    (
        "INN",
        "Сведения о налоговом идентификаторе",
        "Индекс письма из ИФНС",
        "000781328764",
    ),
    (
        "OMS",
        "Электронный полис пациента",
        "Талон к специалисту по ОМС",
        "0005238613902631",
    ),
    (
        "BANK_CARD",
        "На обороте дебетовой карточки",
        "Номер заявки на перевыпуск карты",
        "0001829385174657",
    ),
    (
        "BANK_ACCOUNT",
        "Сведения о счёте в банке",
        "Номер операции по расчётному счёту",
        "00026408269534177243",
    ),
    (
        "PASSPORT",
        "Номер удостоверяющего личность документа",
        "Код офиса замены паспортов",
        "0007246103",
    ),
    (
        "SNILS",
        "Пенсионный номер застрахованного",
        "Регистрационный номер письма из СФР",
        "00045702736",
    ),
    (
        "INN",
        "Идентификатор налогоплательщика",
        "ID почтового отправления ИФНС",
        "000476232018",
    ),
    (
        "OMS",
        "По данным страхования пациента",
        "Код обращения по выдаче ОМС",
        "0004391356820914",
    ),
    (
        "BANK_CARD",
        "По реквизитам платёжной карты",
        "Код списания с банковской карты",
        "0005036827551048",
    ),
    (
        "BANK_ACCOUNT",
        "Реквизиты для перечисления заработной платы",
        "Код поручения на выплату зарплаты",
        "00042697210862130015",
    ),
    (
        "PASSPORT",
        "С основного разворота паспорта",
        "Номер талона на замену паспорта",
        "0005961038",
    ),
    ("SNILS", "Сведения из АДИ-РЕГ", "Номер почтового отправления ПФР", "00064159283"),
    ("INN", "Указанный в ФНС налоговый реквизит", "Код офиса ИФНС", "000418367509"),
    (
        "OMS",
        "В электронном медполисе",
        "Заявка на получение полиса ОМС",
        "0002650823502831",
    ),
    (
        "BANK_CARD",
        "PAN банковской карты",
        "Код платежа по кредитке",
        "0001651928431907",
    ),
    (
        "BANK_ACCOUNT",
        "Реквизиты получателя перевода",
        "Номер запроса о переводе зарплаты",
        "00053096382964517493",
    ),
)

NAMES = (
    ("Составил — ", "Максим Ершов", "Отдел Продаж"),
    ("Согласовала: ", "Вера Морозова", "Служба Поддержки"),
    ("Reviewer: ", "Linh Nguyen", "Product Design"),
    ("Координатор — ", "Lucía Vargas", "New York"),
    ("", "Павел Власов", "Вот Так"),
    ("Проверил: ", "Юрий Антонов", "Тестовый Проект"),
)


def cases():
    for i, (kind, label, service, value) in enumerate(RECORDS):
        for sensitive in (False, True):
            title = label if sensitive else service
            text = (
                f"🗂 Из архива. {title} № {value}. Готово.",
                f'Статус;"{title}";Дата\r\nПринято;"{value}";сегодня',
                f"Страница 3\n{title}\n  {value}\nКопия",
            )[i // 6]
            yield text, value, kind if sensitive else None
    for lead, name, control in NAMES:
        yield lead + name, name, "PERSON"
        yield lead + control, control, None


def run():
    policy = dict(default(), contextEngine=True)
    total = Counter()
    for text, value, kind in cases():
        result = evaluate(policy, text)
        if kind:
            total["targets"] += 1
            hits = result["findings"]
            total["exact"] += (
                len(hits) == 1
                and hits[0]["kind"] == kind
                and result["masked"] == text.replace(value, f"[{kind}]")
            )
        else:
            total["controls"] += 1
            total["alarms"] += bool(result["count"])
    return dict(total)


if __name__ == "__main__":
    print(run())
