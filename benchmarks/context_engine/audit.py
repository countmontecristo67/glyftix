"""Small transfer probe. No data from this module is used for training."""

from glyftix.personal.policy import default, evaluate

PROBES = [
    ("PASSPORT", "В документе гражданина РФ указан 0012345678, выдан ОВД."),
    ("PASSPORT", "Серия с номером документа, удостоверяющего личность — 0012345678"),
    ("SNILS", "Данные для ПФР — 00123456789"),
    ("SNILS", "Индивидуальный лицевой счёт застрахованного 00123456789"),
    ("INN", "Для ИФНС передали идентификатор 0012345678"),
    ("INN", "Идентификатор в базе ФНС 0012345678"),
    ("OMS", "По медицинскому полису пациента 0012345678901234"),
    ("OMS", "Для регистратуры нужен ЕНП 0012345678901234"),
    ("BANK_CARD", "Для держателя карты 0012345678901234"),
    ("BANK_CARD", "Пластик к перевыпуску 0012345678901234"),
    ("BANK_ACCOUNT", "Счёт банка для возврата 00123456789012345678"),
    ("BANK_ACCOUNT", "Куда перечислять средства — 00123456789012345678"),
    (None, "Номер талона 0012345678, дата выдачи неизвестна."),
    (None, "В письме из ИФНС указана партия 0012345678"),
    (None, "ПФР прислал номер обращения 00123456789"),
    (None, "Медицинский полис — код товара 0012345678901234"),
    (None, "Код заказа для держателя карты 0012345678901234"),
    (None, "Счёт банка в архиве, ID файла 00123456789012345678"),
]

if __name__ == "__main__":
    for enabled in (False, True):
        tp = fp = 0
        for expected, text in PROBES:
            r = evaluate(dict(default(), contextEngine=enabled), text)
            exact = any(
                h["kind"] == expected
                and text[h["start"] : h["end"]]
                == "".join(c for c in text if c.isdigit())
                for h in r["findings"]
            )
            tp += exact
            fp += expected is None and r["count"] > 0
        print(enabled, tp, "/12", fp, "/6")
