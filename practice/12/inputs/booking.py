"""Два порядка фиксации и пакетный выбор для четырёх заявок из booking.csv."""
import csv
from dataclasses import dataclass
from datetime import time
from itertools import combinations, permutations
from pathlib import Path


@dataclass(frozen=True)
class Request:
    key: str
    company: str
    room: str
    user: str
    start: int
    end: int

    def conflicts(self, other):
        return ((self.company, self.room) == (other.company, other.room)
                and self.start < other.end and other.start < self.end)


def minute(s):
    t = time.fromisoformat(s)
    if t.tzinfo is not None or t.second or t.microsecond:
        raise ValueError("Для опыта нужно местное время с точностью до минуты")
    return t.hour * 60 + t.minute


def load():
    with Path(__file__).with_suffix(".csv").open(encoding="utf-8-sig", newline="") as src:
        items = {}
        for r in csv.DictReader(src):
            q = Request(r["request_id"], r["company_id"], r["room_number"], r["user_id"],
                        minute(r["from_local"]), minute(r["to_local"]))
            if int(r["arrival_ms"]) != 0 or q.start >= q.end or q.key in items:
                raise ValueError("Проверьте время поступления, интервал и уникальность номера заявки")
            items[q.key] = q
    if set(items) != {"q1", "q2", "q3", "q4"}:
        raise ValueError("Для этого опыта нужны четыре заявки q1, q2, q3 и q4")
    return items


def verify(accepted):
    for a, b in combinations(accepted, 2):
        if a.conflicts(b):
            raise ValueError(f"Двойное бронирование по заявкам {a.key} и {b.key}")


def summary(accepted):
    names = ", ".join(sorted(x.key for x in accepted)) or "нет"
    minutes = sum(x.end-x.start for x in accepted if x.company == "A")
    return f"Приняты {names}. Занято в A за день, мин {minutes}"


def immediate(order, verbose=False):
    # Для выбранного порядка проверка и фиксация считаются неделимыми.
    # Повтор той же команды возвращает исходный ответ, включая отказ.
    saved, accepted = {}, []
    for q in order:
        bookings_before = len(accepted)
        decisions_before = len(saved)
        replay = q.key in saved
        if replay:
            before, status, result = saved[q.key]
            if before != q:
                raise ValueError("У запроса с прежним ключом изменилось содержимое")
        else:
            if any(q.conflicts(a) for a in accepted):
                status, result = 409, "интервал занят"
            else:
                accepted.append(q)
                status, result = 201, f"бронь №{len(accepted)}"
            saved[q.key] = q, status, result
        verify(accepted)
        if verbose:
            print(q.key, "повтор" if replay else "первый запрос", status, result,
                  "| новых броней", len(accepted) - bookings_before,
                  "| новых решений", len(saved) - decisions_before)
            print(" ", summary(accepted))
    return frozenset(a.key for a in accepted)


def batch(items):
    # Полный перебор подходит только для маленькой выборки.
    for size in range(len(items), -1, -1):
        for selected in combinations(items, size):
            if all(not a.conflicts(b) for a, b in combinations(selected, 2)):
                return selected


def main():
    items = load()
    for order in ["q1 q2 q3 q4 q1", "q2 q1 q3 q4 q1"]:
        print("Порядок фиксации", order)
        immediate([items[k] for k in order.split()], True)
    variants = {}
    for order in permutations(items.values()):
        accepted = immediate(order)
        variants[accepted] = variants.get(accepted, 0) + 1
    print("Результаты для всех порядков фиксации")
    for result, count in variants.items():
        print(summary([items[k] for k in result]), "| Число порядков", count)
    optimum = batch(list(items.values()))
    verify(optimum)
    print("Максимум встреч в одном пакете.", summary(optimum))
    print("Понедельник. Средние значения за 900 секунд")
    print("Чтений в секунду", round(30000*3/900, 2))
    print("Заявок в секунду", round(6000/900, 2))
    print("Отдельный профиль лекции. При одновременных пиках ожидаем 255 запросов в секунду.")
    for copies, per_instance in [(3, 100), (3, 150), (6, 100)]:
        remaining = copies * 2 // 3
        print("Экземпляров до отказа", copies, "| После отказа зоны", remaining,
              "| Мощность одного", per_instance, "| Запас в запросах/с", remaining * per_instance - 255)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as exc:
        raise SystemExit(f"Проверьте booking.csv и порядок заявок. {exc}") from None
