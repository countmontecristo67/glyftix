"""Synthetic fixtures and JavaScript bridge for benchmarks.compare."""

import json
from pathlib import Path

from glyftix.browser import reversible_ranges

ROOT = Path(__file__).resolve().parent

NAMES = """Иванов Александр Сергеевич
Петрова Анна Викторовна
Сидоров Дмитрий Андреевич
Кузнецова Мария Александровна
Смирнов Алексей Павлович
Волкова Екатерина Игоревна
Орлов Максим Олегович
Морозов Кирилл Денисович
Васильева Ольга Николаевна
Новиков Артём Михайлович
Соколова Дарья Романовна
Фёдоров Иван Петрович
Зайцева Алина Сергеевна
Крылов Николай Викторович
Белова Ирина Павловна
Лебедев Фёдор Олегович""".splitlines()


def item(group, *chunks):
    text = ""
    gold = []
    for part in chunks:
        if isinstance(part, str):
            text += part
        else:
            kind, value = part
            gold.append((len(text), len(text) + len(value), kind))
            text += value
    return group, text, gold


def cases():
    for i in range(200):
        suffix = f"{i:03}"
        phone = f"+7 (000) 555-{i // 100:02}-{i % 100:02}"
        email = f"client{suffix}@example.test"
        order = str(61000000 + i)
        name = NAMES[i % 16]
        yield item("Телефон РФ", "Перезвони ", ("PHONE", phone))
        yield item(
            "Телефон США",
            "📞 Call ",
            ("PHONE", f"+1 (202) 555-{100 + i % 100:04}"),
            f" / case {i}",
        )
        yield item(
            "Юникод",
            "Контакт ",
            ("PHONE", f"+7\u00a0000\u2011555\u2011{i // 100:02}\u2011{i % 100:02}"),
        )
        yield item("Другие страны", "Связь ", ("PHONE", f"+44 20 7946 {i:04}"))
        yield item(
            "Почта", "Ответь на ", ("EMAIL", f"client.qa+{i}@sub.example.org"), "."
        )
        yield item(
            "Почта с пробелами",
            "Контакт ",
            ("EMAIL", f"user{i} [at] example [dot] test"),
        )
        yield item("ФИО", f"Запись {i}\nФИО: ", ("PERSON", name))
        inflected = [
            "Петровой Анне Викторовне",
            "Орлову Максиму Олеговичу",
            "Сидорову Дмитрию Андреевичу",
            "Соколовой Дарье Романовне",
        ]
        yield item(
            "Склонение ФИО",
            "Отправь ",
            ("PERSON", inflected[i % 4]),
            f" письмо по заявке {i}.",
        )
        yield item(
            "Адрес",
            "Адрес доставки: ",
            ("ADDRESS", f"г. Казань, ул. Тестовая, д. {i + 1}, кв. 8"),
        )
        yield item(
            "Заказ",
            ["По номеру заказа ", "Для номера заказа ", "Заказ № ", "О заказе "][i % 4],
            ("ORDER_ID", order),
        )
        yield item(
            "Договор", "Согласно договору № ", ("CONTRACT_ID", f"QA-{30000 + i}")
        )
        yield item(
            "Повторы",
            "✉️ ",
            ("EMAIL", email),
            " или ",
            ("PHONE", phone),
            ". Копия: ",
            ("EMAIL", email),
        )
        yield item(
            "JSON",
            '{"email":"',
            ("EMAIL", email),
            '","phone":"',
            ("PHONE", phone),
            '"}',
        )
        yield item(
            "Сеть",
            "Узел ",
            ("IP_ADDRESS", f"192.0.2.{i + 1}"),
            ", интерфейс ",
            ("MAC_ADDRESS", f"02:00:00:00:00:{i:02x}"),
        )
        yield item(
            "Документы",
            "Паспорт: ",
            ("PASSPORT", f"00 00 {100000 + i}"),
            "; Дата рождения: ",
            ("BIRTH_DATE", f"{1 + i % 28:02}.03.1995"),
        )
        yield item("Карта", f"Тест {i}. Карта ", ("BANK_CARD", "4242 4242 4242 4242"))
        yield item("Пароль", "password=", ("CREDENTIAL", f"FAKE_ONLY_demo_{suffix}!"))
        yield item(
            "Код подтверждения", "Код подтверждения: ", ("CREDENTIAL", str(100000 + i))
        )
        yield item(
            "Ключ API", "API_KEY=", ("CREDENTIAL", f"SYNTHETIC_ONLY_{suffix}_INVALID")
        )
        yield item(
            "Смешанный BLOCK",
            "Почта ",
            ("EMAIL", email),
            "\ntoken=",
            ("CREDENTIAL", f"synthetic_invalid_{i}"),
        )
        yield item(
            "Обычные числа", f"Обработано {31000000 + i} строк, размер {1024 + i} МБ."
        )
        yield item(
            "Слова с заглавной",
            [
                "Вот Так Иногда Пишут Люди",
                "Техническая Поддержка",
                "Большое Спасибо За Помощь",
                "Новый Год и День Победы",
            ][i % 4]
            + f". Пример {i}.",
        )
        yield item(
            "Технические строки",
            f"build_{i} v3.14.{i % 10} 16:45 UTC, тестов {i + 10}, ответ 200.",
        )
        yield item("Пустые поля", f"Строка {i}\nФИО:\nТелефон:\nПочта:")
        yield item(
            "Чистая переписка",
            f"Встречу перенесли на {1 + i % 28:02}.12.2026 в 10:30. Ожидается {i + 2} участников.",
        )


def manual(n=16):
    chunks = [
        "Составь таблицу из всех карточек ниже. Колонки — ФИО, телефон, почта, адрес, заказ, договор. Не меняй ни одного символа внутри квадратных скобок, сохрани все повторы. После таблицы отдельным списком повтори телефон и почту каждого клиента.\n"
    ]
    for i, name in enumerate(NAMES[:n], 1):
        chunks.extend(
            [
                f"\nКарточка {i:02}\nФИО: ",
                ("PERSON", name),
                "\nТелефон: ",
                ("PHONE", f"+7 (000) 555-01-{i:02}"),
                "\nПочта: ",
                ("EMAIL", f"qa{i:02}@example.test"),
                "\nАдрес доставки: ",
                ("ADDRESS", f"г. Казань, ул. Учебная, д. {i}, кв. {i + 6}"),
                "\nНомер заказа: ",
                ("ORDER_ID", str(71000000 + i)),
                "\nНомер договора: ",
                ("CONTRACT_ID", f"QA-{81000 + i}"),
                "\n",
            ]
        )
    return item("CRM", *chunks)


def test_vault(pipe, text, r):
    req = [
        text,
        {"action": r["action"], "masked": r["masked"], "ranges": reversible_ranges(r)},
    ]
    pipe.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
    pipe.stdin.flush()
    return json.loads(pipe.stdout.readline())
