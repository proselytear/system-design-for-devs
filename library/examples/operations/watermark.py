"""Два непересекающихся окна одной карты. Время в секундах от 10:00:00."""
import csv
import sqlite3
from pathlib import Path

WINDOW, DELAY, CORRECTION = 300, 30, 120


def seconds(text):
    h, m, s = map(int, text.split(":"))
    return (h - 10) * 3600 + m * 60 + s


def database():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE seen (id TEXT PRIMARY KEY, occurred INTEGER, rubles INTEGER);
        CREATE TABLE windows (slot INTEGER PRIMARY KEY, total INTEGER, late INTEGER);
        INSERT INTO windows VALUES (0,0,0), (1,0,0);
    """)
    return db


def apply(db, key, occurred, received, rubles):
    slot = occurred // WINDOW
    if slot not in (0, 1) or received < occurred or rubles <= 0:
        raise ValueError("Проверьте время и сумму")
    watermark = received - DELAY
    end = (slot + 1) * WINDOW
    with db:
        inserted = db.execute("INSERT INTO seen VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                              (key, occurred, rubles)).rowcount
        if not inserted:
            original = db.execute("SELECT occurred, rubles FROM seen WHERE id=?", (key,)).fetchone()
            if original != (occurred, rubles):
                raise ValueError("Изменено содержание операции")
            return "duplicate"
        if watermark >= end + CORRECTION:
            db.execute("UPDATE windows SET late=late+? WHERE slot=?", (rubles, slot))
            return "late"
        db.execute("UPDATE windows SET total=total+? WHERE slot=?", (rubles, slot))
        return "correct" if watermark >= end else "add"


def snapshots(db):
    return db.execute("SELECT total, late FROM windows ORDER BY slot").fetchall()


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    db = database()
    timeline = []
    with Path(__file__).with_name("operations.csv").open(encoding="utf-8", newline="") as src:
        for row in csv.DictReader(src):
            payload = (row["id"], seconds(row["event_time"]), int(row["rubles"]))
            timeline.append((seconds(row["received_time"]), payload))
    check(len(timeline) == 7, "Ожидаются семь операций")
    # Часы двигаются даже при отсутствии событий. В момент публикации сначала работает таймер.
    timeline.extend([(330, None), (360, None), (630, None)])
    expected = {330: (0, 300), 360: (0, 700), 630: (1, 700)}
    for now, payload in sorted(timeline, key=lambda x: (x[0], x[1] is not None)):
        if payload is None:
            slot, expected_total = expected[now]
            total = snapshots(db)[slot][0]
            check(total == expected_total, (now, total))
            print(f"10:{now//60:02}:{now%60:02}  окно {slot+1}  {total} руб.")
            continue
        key, occurred, rubles = payload
        result = apply(db, key, occurred, now, rubles)
        expected_action = {"D": "correct", "F": "late"}.get(key, "add")
        check(result == expected_action, (key, result))
    check(snapshots(db) == [(700, 600), (700, 0)], snapshots(db))
    check(apply(db, "D", 299, 631, 400) == "duplicate", "Повтор не распознан")
    try:
        apply(db, "D", 299, 632, 401)
    except ValueError as exc:
        check(str(exc) == "Изменено содержание операции", exc)
    else:
        raise AssertionError("Принята изменённая сумма")
    reconciled = [total + late for total, late in snapshots(db)]
    check(reconciled == [1300, 700] and [x >= 1000 for x in reconciled] == [True, False], reconciled)
    check(db.execute("SELECT count(*) FROM seen").fetchone()[0] == 7, "Лишняя запись")
    print("Сверка с F даёт 1300 и 700 руб. Порог 1000 достигнут только в первом окне.")
    db.close()

    edge = database()
    check(apply(edge, "left", 299, 449, 1) == "correct", "Последняя секунда исправления")
    check(apply(edge, "cut", 299, 450, 1) == "late", "Граница закрытия окна")
    check(apply(edge, "right", 300, 450, 1) == "add", "Граница между окнами")
    edge.close()
    print("PASS 7 операций, повтор, конфликт и границы 10:05:00 и 10:07:30")


if __name__ == "__main__":
    main()
