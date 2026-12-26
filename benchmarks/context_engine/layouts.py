"""Synthetic form layouts. Score exact spans, policy and preservation separately."""

from collections import Counter
from dataclasses import dataclass

from glyftix.personal.policy import default, evaluate


@dataclass(frozen=True)
class Form:
    uid: str
    family: str
    text: str
    targets: tuple[tuple[int, int, str], ...]
    repeats: tuple[int, ...] = ()
    source: str = "table"

    @property
    def cells(self):
        return tuple(
            (
                self.text.count("\n", 0, a),
                self.text[self.text.rfind("\n", 0, a) + 1 : a].count(
                    ";" if self.family == "adjacent" else "\t"
                ),
            )
            for a, _, _ in self.targets
        )

    @property
    def action(self):
        return "MASK" if self.targets else "ALLOW"

    @property
    def readable(self):
        cursor = 0
        for start, end, _ in self.targets:
            yield cursor, start
            cursor = end
        yield cursor, len(self.text)

    @property
    def expected(self):
        spans = list(self.readable)
        chunks = [self.text[a:b] for a, b in spans]
        for i, (_, _, kind) in enumerate(self.targets):
            chunks[i] += f"[{kind}]"
        return "".join(chunks)


def forms():
    for i, (kind, width, field, control) in enumerate(
        (
            (
                "PASSPORT",
                10,
                "Реквизиты внутреннего паспорта",
                "Номер анкеты на паспорт",
            ),
            (
                "PASSPORT",
                10,
                "Документ, удостоверяющий личность",
                "Код заявления на выдачу паспорта",
            ),
            (
                "BANK_ACCOUNT",
                20,
                "Счёт в банке для зачисления",
                "Счёт на оплату ремонта",
            ),
            ("BANK_CARD", 16, "Данные дебетовой карты", "Код транзакции по карте"),
            ("INN", 12, "Идентификатор налогоплательщика", "Номер обращения в ФНС"),
            ("SNILS", 11, "Пенсионный страховой номер", "Номер заявления в СФР"),
            ("OMS", 16, "Единый номер полиса ОМС", "Идентификатор заявки на полис"),
        )
    ):
        value = ("000" + str(20 + i) + "715043627519083")[:width]
        for reverse in (False, True):
            labels = [field, control]
            if reverse:
                labels.reverse()
            prefix = "📋;" + ";".join(f'"{label}"' for label in labels) + "\r\n"
            text = prefix + f'🟢;"{value}";"{value}"'
            start = text.rindex(value) if reverse else text.index(value)
            yield Form(
                f"adjacent-{i}-{int(reverse)}",
                "adjacent",
                text,
                ((start, start + width, kind),),
                (text.rindex(value),),
            )
    for i, (a, b) in enumerate(
        (
            ("Серия паспорта РФ", "Номер"),
            ("Серия", "Номер паспорта"),
            ("Паспорт (серия)", "Паспорт (номер)"),
            ("Серия документа", "Номер документа"),
            ("Серия товара", "Номер партии"),
        )
    ):
        text = f"📎\t{a}\t{b}\tКод\nА\t00 12\t003456\t003456"
        targets = (
            tuple(
                (text.index(v), text.index(v) + len(v), "PASSPORT")
                for v in ("00 12", "003456")
            )
            if i < 3
            else ()
        )
        yield Form(f"split-{i}", "split", text, targets, (text.rindex("003456"),))
    for i, label in enumerate(
        (
            "Номер заявления на получение паспорта",
            "Талон выдачи паспорта",
            "Код анкеты для оформления паспорта",
            "Номер заявки на оформление загранпаспорта",
            "Идентификатор обращения в СФР",
        )
    ):
        yield Form(
            f"control-{i}", "control", f"📨 {label}: 0001243567", (), source="text"
        )


def measure(enabled=True):
    counts = Counter()
    policy = dict(default(), contextEngine=enabled)
    for form in forms():
        result = evaluate(policy, form.text)
        found = {(h["start"], h["end"], h["kind"]) for h in result["findings"]}
        gold = set(form.targets)
        counts["cases"] += 1
        counts["gold"] += len(gold)
        counts["exact"] += len(found & gold)
        counts["extra"] += len(found - gold)
        counts["damaged"] += any(
            a < end and start < b for a, b, _ in found for start, end in form.readable
        )
        counts["action_errors"] += result["action"] != form.action
        counts["correct"] += (
            result["masked"] == form.expected
            and found == gold
            and result["action"] == form.action
        )
    return dict(counts)


if __name__ == "__main__":
    for enabled in (False, True):
        print(enabled, measure(enabled))
