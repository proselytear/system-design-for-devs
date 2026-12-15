"""Два обработчика одного платежа и независимый расчёт очереди."""
import argparse
import csv
from fractions import Fraction
from pathlib import Path


def payment_race(first, second):
    state, version = "AUTHORIZED", 7
    both_read = version
    emitted = 0
    for action in (first, second):
        expected = both_read
        if expected != version:
            print("  Конфликт версии, перечитываем", state, version)
            expected = version
        if state == "CAPTURED":
            print("  Итог уже зафиксирован, таймер остановлен")
            continue
        if action == "timer" and state == "AUTHORIZED":
            state = "UNKNOWN"
        elif action == "bank" and state in ("AUTHORIZED", "UNKNOWN"):
            state = "CAPTURED"
            emitted += 1
        else:
            raise ValueError(action)
        version = expected + 1
        print(" ", action, state, version)
    assert state == "CAPTURED" and emitted == 1


def queue(after):
    capacity, service, arrival, duration = 600, 100, 120, 45
    full = Fraction(capacity, arrival - service)
    for t in (full, duration):
        received = arrival * t
        done = service * t
        waiting = received - done
        local = min(capacity, waiting)
        pending = waiting - local
        print(t, "с, принято", received, "завершено", done,
              "локально", local, "у источника сверх выданных", pending)
        assert done + local + pending == received
    if after >= service:
        print("При постоянном поступлении", after, "в секунду долг не исчезнет")
        return
    drain = Fraction(waiting, service - after)
    assert received + after * drain == done + service * drain
    print("После всплеска до пустой очереди, с", float(drain))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--after", type=int, default=70, help="заданий/с после всплеска")
    args = parser.parse_args()
    if args.after < 0:
        parser.error("Нужна неотрицательная скорость")
    with Path(__file__).with_name("order-100.csv").open(encoding="utf-8") as data:
        events = {row["step"]: row for row in csv.DictReader(data)}
    assert events["E6"]["payment_status"] == "AUTHORIZED"
    print("После E6, заказ", events["E6"]["order_id"])
    print("Первым сработал таймер")
    payment_race("timer", "bank")
    print("Первым пришло подтверждение банка")
    payment_race("bank", "timer")
    print("Отдельный опыт с очередью")
    queue(args.after)
