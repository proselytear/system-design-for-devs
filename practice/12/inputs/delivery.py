"""Доставка o17. Запуск из папки с delivery.csv командой python3 delivery.py."""
import csv
from datetime import datetime
from pathlib import Path
from typing import NamedTuple


class Point(NamedTuple):
    name: str
    courier: str
    measured: int
    x: int
    y: int


def require(ok, message):
    if not ok:
        raise ValueError(message)


def seconds(value):
    t = datetime.strptime(value, "%H:%M:%S")
    return t.hour * 3600 + t.minute * 60 + t.second


def time_of(t):
    return f"{t // 3600:02}:{t // 60 % 60:02}:{t % 60:02}"


def load():
    events = []
    with Path(__file__).with_suffix(".csv").open(encoding="utf-8-sig", newline="") as src:
        for row in csv.DictReader(src):
            require((row["order_id"], row["courier_id"]) == ("o17", "c12"),
                    "Для опыта нужны позиции заказа o17 и курьера c12")
            p = Point(row["position_id"], row["courier_id"], seconds(row["measured_utc"]),
                      int(row["x_m"]), int(row["y_m"]))
            arrived = seconds(row["received_utc"])
            require(p.measured <= arrived, f"{p.name} принята раньше измерения")
            events.append((arrived, p))
    require(len(events) == len({p.measured for _, p in events}) == 4,
            "Нужны четыре разных момента измерения")
    require({p.name for _, p in events} == {"g101", "g102", "g114", "g115"},
            "Нужны g101, g102, g114 и g115")
    return sorted(events, key=lambda event: event[0])


def describe(p, now):
    return f"{p.name} измерена в {time_of(p.measured)}, возраст {now - p.measured} с"


def replay(title, events, stop=False):
    print("\n" + title)
    history = {}
    latest = None
    pending = stop
    at = seconds("12:05:04")
    snapshot = None
    for now, point in sorted(events, key=lambda event: event[0]):
        saved = history.setdefault(point.name, point)
        require(saved == point, f"Две разные точки с номером {point.name}")
        if pending and point.name == "g114":
            print(time_of(now), "g114 в истории. Остановка до обновления карты и подтверждения.")
            pending = False
            continue
        # Даже при повторе проверяем, успела ли карта получить обновление.
        if latest is None or point.measured > latest.measured:
            latest = point
        require(latest == max(history.values(), key=lambda p: p.measured),
                "Карта по времени измерения отстаёт от сохранённой истории")
        print(time_of(now), point.name, f"задержка {now - point.measured} с")
        print("  По приёму", describe(point, now))
        print("  По измерению", describe(latest, now))
        if now <= at:
            snapshot = point, latest
    if snapshot:
        print("Карта в", time_of(at), "по приёму и по измерению")
        for p in snapshot:
            print(" ", describe(p, at), f"координаты ({p.x}, {p.y}) м")
    print("Маршрут", *(p.name for p in sorted(history.values(), key=lambda p: p.measured)))
    return history, point, latest


def reassignment(points):
    change = seconds("12:05:02")
    print("\nВ отдельном опыте Dispatch назначил c18 с", time_of(change))
    seen = set()
    for now, p in points:
        owner_at_measurement = "c12" if p.measured < change else "c18"
        owner_at_receipt = "c12" if now < change else "c18"
        valid = p.courier == owner_at_measurement
        current = valid and p.courier == owner_at_receipt
        if current:
            seen.add(p.name)
        print(p.name, "подходит для истории", "да" if valid else "нет",
              "допущена к сравнению на карте", "да" if current else "нет")
    require("g115" not in seen, "Проверьте время измерения и смены курьера для g115")


def flow(bursts):
    print("\n" + ("Синхронно каждые пять секунд" if bursts else "Равномерное поступление"))
    received = written = debt = peak = 0
    for t in range(120):
        couriers = 20000 if t < 60 else 10000
        incoming = couriers // 5
        if bursts:
            incoming = couriers if t % 5 == 0 else 0
        received += incoming
        debt += incoming
        peak = max(peak, debt)
        completed = min(debt, 3000)
        written += completed
        debt -= completed
        require(0 <= debt == received - written, "Нарушен баланс очереди")
        if t + 1 in (1, 5, 60, 61, 65, 119, 120):
            print(t + 1, "с. Поступило", received, "записано", written, "осталось", debt)
        if t >= 60 and debt == 0:
            print("Очередь опустела через", t + 1 - 60, "с после спада")
            break
    print("Максимум в очереди до обработки за секунду", peak)


def main():
    events = load()
    source = replay("Поступления из delivery.csv", events)
    early = [(p.measured + 1 if p.name == "g102" else t, p) for t, p in events]
    restored = replay("Без задержки g102. Точка приходит через секунду после измерения", early)
    require(source[0] == restored[0], "Перестановка изменила историю")
    t, point = next(e for e in events if e[1].name == "g114")
    repeated = events + [(t + 1, point)]
    for stop, stage in [(False, "после обновления карты"), (True, "после записи истории")]:
        retry = replay("Сбой " + stage + ". Повтор g114 через секунду", repeated, stop)
        require(source == retry, "Повтор изменил итоговую позицию или содержимое истории")
    before = [(t, p) for t, p in events if t <= seconds("12:05:03")]
    previous = replay("Состояние при получении g102", before)
    point = next(p for _, p in events if p.name == "g102")
    retry = replay("Перезапуск после g102. Повтор в 12:05:04", before + [(seconds("12:05:04"), point)])
    require(previous == retry, "Повтор g102 изменил карту или историю")
    reassignment(events)
    print("\nЗа четыре часа половина из 300 000 заказов и 20 000 курьеров на линии.")
    print("В среднем заказов в секунду", round(150000 / (4 * 3600), 4))
    print("В среднем точек в секунду", 20000 // 5)
    print("Обработчик пишет до 3 000 точек в секунду. Через минуту осталось 10 000 курьеров.")
    flow(False)
    flow(True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, csv.Error) as error:
        raise SystemExit(f"Проверьте исходные данные опыта. {error}") from None
