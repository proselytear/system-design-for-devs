"""Опыт с фиксированным окном одного пользователя. Все записи живут в памяти."""
import csv
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read_rows():
    with Path(__file__).with_suffix('.csv').open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    check([r["delivery_id"] for r in rows] == ["d1", "d2", "d3", "d4"],
          "Откройте исходную выборку d1, d2, d3, d4 без перестановки строк.")
    for r in rows:
        check(r["user_id"] == "u12" and r["result"] == "failed", "Ожидаются отказы u12.")
        for field in ("event_utc", "received_utc"):
            datetime.strptime(r[field], "%H:%M:%S")
        check("12:00:00" <= r["event_utc"] < "12:10:00", "Действие вне окна.")
        check(r["event_utc"] <= r["received_utc"], "Приём указан раньше действия.")
    check(rows == sorted(rows, key=lambda x: x["received_utc"]), "Проверьте порядок приёма.")
    for field in ("event_id", "action_id", "event_utc"):
        check(rows[1][field] == rows[3][field], "В d4 ожидается повтор d2.")
    return rows


def replay(rows, jobs, cases, lose_reply=False):
    # При пересчёте очищаем показатели, но сохраняем журнал заданий и дела.
    actions, minutes = {}, Counter()
    trigger = None
    for r in rows:
        key = (r["user_id"], r["action_id"])
        minute = r["event_utc"][:5]
        before = minutes[minute]
        if key not in actions:
            actions[key] = r["event_utc"]
            minutes[minute] += 1
        check(actions[key] == r["event_utc"], "У одного действия разное время.")
        check(sum(minutes.values()) == len(actions), "Расхождение минут и окна.")
        if len(actions) == 3 and trigger is None:
            trigger = r["received_utc"]
            # День общий для всей выборки. В данных за несколько дней нужна и дата.
            alert = (r["user_id"], "three-failures", "12:00:00")
            if alert not in jobs:
                jobs[alert] = None
                case = cases.setdefault(alert, len(cases) + 1)
                if lose_reply:
                    print(f"  Ответ потерян. Задание без номера дела, у приёмника дело {case}.")
                    check(jobs[alert] is None and len(cases) == 1, "Неверная точка сбоя.")
                    # Отправитель перезапускается и читает неподтверждённое задание.
                    pending, = [k for k, receipt in jobs.items() if receipt is None]
                    case = cases.setdefault(pending, len(cases) + 1)
                    print(f"  Повтор с тем же ключом. Второй вызов вернул дело {case}.")
                jobs[alert] = case
        check(len(jobs) == len(cases) <= 1, "Лишнее дело или задание.")
        print(r["delivery_id"], r["received_utc"], r["event_id"],
              f"минута действия {minute}, было {before}, стало {minutes[minute]},",
              "действия", ",".join(sorted(action for _, action in actions)),
              f"заданий {len(jobs)}, дел {len(cases)}")
    unique = {(r["user_id"], r["action_id"]): r["event_utc"] for r in rows}
    totals = Counter(t[:5] for t in unique.values())
    check(minutes == totals, "Пакетная сверка дала другие значения.")
    check(trigger and len(actions) == 3 and list(jobs.values()) == [1], "Проверьте порог.")
    return trigger, dict(minutes)


def unprotected():
    print("\nПриёмник без защиты от повторов и без поиска по ключу")
    for first_accepted in (False, True):
        # В обоих случаях у отправителя нет ответа. Второй вызов всегда принимается.
        count = int(first_accepted) + 1
        first = "зарегистрировано" if first_accepted else "не зарегистрировано"
        print(f"Таймаут. Первое дело {first}. После повтора дел {count}.")


def capacity():
    incoming, rate, size = 50_000, 75_000, 600
    stop, limit = 120, 300
    backlog = incoming * stop
    available = limit - stop
    drain = backlog / (rate - incoming)
    total = incoming * limit
    minimum = (total + available - 1) // available
    print(f"\nПри {incoming} событиях/с за {stop} с накопилось {backlog} событий.")
    print(f"До сжатия без копий {backlog * size / 10**9:g} ГБ.")
    print(f"При {rate} событиях/с разбор занял {drain:g} с после запуска,",
          f"от остановки {stop + drain:g} с. Цель {limit} с.")
    for speed in (minimum - 1, minimum):
        margin = speed * available - total
        print(f"При {speed} событиях/с за {available} с запас мощности в событиях {margin:+d}.")
    check((minimum - 1) * available < total <= minimum * available, "Ошибка округления.")
    check(drain * rate == (stop + drain) * incoming, "Нарушен баланс событий.")


def main():
    rows = read_rows()
    jobs, cases = {}, {}
    print("Один день, UTC. Действия u12 с 12:00 включительно до 12:10 исключительно.")
    print("Первый прогон. Теряем ответ после регистрации дела.")
    baseline = replay(rows, jobs, cases, lose_reply=True)
    time = datetime.strptime(baseline[0], "%H:%M:%S")
    hourly = time.replace(minute=0, second=0) + timedelta(hours=1)
    wait = int((hourly - time).total_seconds())
    print(f"Сигнал сразу в {time:%H:%M:%S}, по расписанию в {hourly:%H:%M:%S}, ожидание {wait} с.")
    print("\nПолный пересчёт с прежним журналом заданий")
    check(replay(rows, jobs, cases) == baseline, "Пересчёт изменил результат.")
    unprotected()
    print("\nОтдельный прогон с новым событием e94 для прежнего действия a22")
    d5 = dict(rows[1], delivery_id="d5", event_id="e94", received_utc="12:06:00")
    modified = rows[:2] + [d5] + rows[2:]
    check(replay(modified, {}, {}) == baseline, "Повтор действия сдвинул порог.")
    events = set()
    for r in modified:
        events.add(r["event_id"])
        if len(events) == 3:
            print("Если считать разные события, порог достигнут в", r["received_utc"])
            check(r["received_utc"] < baseline[0], "Контрпример не сработал.")
            break
    capacity()


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, csv.Error) as error:
        raise SystemExit(f"Проверьте analytics.csv. {error}") from None
