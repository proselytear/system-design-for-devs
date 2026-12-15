"""Локальная сверка. Читает данные рядом с программой и не изменяет их."""
import argparse
import csv
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parent


HINTS = {
    "days_or_more": "Считайте выпуски, в каждом из которых задержка составила хотя бы сутки. В releases.csv указаны часы.",
    "payments_days_or_more": "Среди задержек от суток выделите только связанные с независимым изменением Payments.",
    "decision": "Запишите ваш выбор для магазина с учётом журнала выпусков.",
    "evidence": "Сравните наблюдаемую задержку с выбранным порогом пересмотра решения.",
    "payment_ms": "Отсчитайте миллисекунды от начала попытки до подтверждения полного списания.",
    "notification_ms": "Сравните время приёма сообщения шлюзом с моментом записи финального состояния в Orders.",
    "order_version_at_E7": "Восстановите последнюю версию заказа в Orders на момент E7. Не используйте номер события.",
    "order": "Опишите состояние заказа сразу после указанного события.",
    "reservation": "Где находится последняя упаковка в этой ветке? Укажите состояние резерва.",
    "payment": "Что знает Payments в этот момент? Если попытки ещё нет, укажите это словами.",
    "next_step": "Назовите безопасное действие с учётом возможной повторной доставки.",
    "safe_to_finish_when": "По каким записям можно убедиться, что ветка завершена?"
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, f"Ключ {key!r} встречается дважды. Оставьте одно значение.")
        result[key] = value
    return result


def invalid_number(value):
    raise ValueError(f"{value} недопустимо в JSON. Введите конечное число.")


def read(name):
    try:
        with (ROOT / name).open(encoding="utf-8-sig", newline="") as src:
            if name.endswith(".json"):
                data = json.load(src, object_pairs_hook=unique_pairs, parse_constant=invalid_number)
                require(isinstance(data, dict), "Внешний уровень должен быть объектом JSON в фигурных скобках.")
                return data
            rows = csv.DictReader(src, strict=True)
            fields = rows.fieldnames
            require(fields and all(fields) and len(fields) == len(set(fields)), "Проверьте заголовки столбцов CSV.")
            data = list(rows)
            require(data and all(None not in row and None not in row.values() for row in data),
                    "Проверьте число столбцов и наличие строк в CSV.")
            return data
    except FileNotFoundError:
        raise SystemExit(f"Нет файла {name} рядом с check.py. Восстановите его из копии этого практикума.") from None
    except UnicodeError:
        raise SystemExit(f"Сохраните {name} в кодировке UTF-8.") from None
    except json.JSONDecodeError as err:
        raise SystemExit(f"Ошибка JSON в {name}, строка {err.lineno}, столбец {err.colno}. "
                         "Проверьте скобки, запятые, двойные кавычки и десятичную точку.") from None
    except (OSError, ValueError, csv.Error, RecursionError) as err:
        raise SystemExit(f"Проверьте {name}. {err}") from None


def hint(name):
    return HINTS.get(name) or HINTS.get(name.rsplit(".", 1)[-1], "")


def agrees(value, target):
    if type(target) is int:
        return value == target
    try:
        return abs(value - target) <= 0.000051
    except OverflowError:
        return False


def verify(work, expected, prefix=""):
    errors = []
    for key, target in expected.items():
        name = prefix + key
        value = work.get(key)
        if key not in work:
            errors.append(name + " отсутствует в work.json. Сверьте имя и вложенность с исходным шаблоном.")
        elif isinstance(target, dict):
            if isinstance(value, dict):
                errors.extend(verify(value, target, name + "."))
            else:
                errors.append(name + " должно быть группой полей в фигурных скобках. Проверьте вложенность в шаблоне.")
        elif value is None:
            errors.append(name + " пока не заполнено")
        elif target is str:
            if not isinstance(value, str) or not value.strip():
                errors.append(name + " требует пояснения. Введите текст в двойных кавычках.")
        elif type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
            errors.append(name + " должно быть конечным числом без кавычек. Для дробной части используйте точку.")
        elif not agrees(value, target):
            errors.append(name + " требует пересчёта")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", action="store_true", help="сверить заполненный work.json")
    args = parser.parse_args()
    expected = model()
    work = read("work.json")
    print("Входные данные прочитаны.", flush=True)
    if not args.work:
        print("Для самопроверки заполните work.json и запустите python3 check.py --work")
        return
    errors = verify(work, expected)
    if errors:
        messages = []
        first_blank = True
        for error in errors:
            messages.append(error)
            blank = error.endswith("пока не заполнено")
            tip = hint(error.split()[0])
            if tip and (not blank or first_blank):
                messages.append("  " + tip)
            if blank:
                first_blank = False
        messages.append("Сохраните правки в work.json и повторите python3 check.py --work. В self-check.md есть ручная проверка.")
        raise SystemExit("\n".join(messages))
    print("Числа согласованы, поля заполнены. Проверьте ход решения и схемы по self-check.md.")


def model():
    releases, events = read("releases.csv"), read("order-100.csv")
    require([r["week"] for r in releases] == list("1234"), "В журнале ожидается четыре недели")
    require([r["step"] for r in events] == ["E" + str(i) for i in range(1, 11)], "Проверьте метки E1 по E10")
    at = {r["action"]: int(r["at_ms"]) for r in events}
    require(len(at) == len(events), "В order-100.csv повторяется имя события.")
    require(list(at.values()) == sorted(at.values()), "События должны идти по времени")
    late = [r for r in releases if int(r["delay_hours"]) >= 24]
    branches = ("second_buyer", "declined_before_auth", "declined_after_auth", "lost_capture", "duplicate_capture")
    return dict(
        releases=dict(days_or_more=len(late),
                      payments_days_or_more=sum(r["reason"] == "payments" for r in late), decision=str, evidence=str),
        trace=dict(payment_ms=at["PaymentCaptured"] - at["PaymentRequested"],
                   notification_ms=at["Accepted"] - at["OrderConfirmed"],
                   order_version_at_E7=int(events[6]["version"])),
        branches={case: dict(order=str, reservation=str, payment=str, next_step=str,
                             safe_to_finish_when=str) for case in branches},
    )


if __name__ == "__main__":
    try:
        main()
    except KeyError as error:
        raise SystemExit(f"В исходных данных нет поля или строки {error}. Сравните имена с исходной копией.") from None
    except (TypeError, ValueError, ArithmeticError, AttributeError, IndexError) as error:
        raise SystemExit(f"Проверьте исходные данные и единицы измерения. {error}") from None
