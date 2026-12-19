"""Последняя упаковка. Гонка двух заказов и повтор одной операции."""
import csv
import sqlite3
from contextlib import closing
from pathlib import Path


def database():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE stock (sku TEXT PRIMARY KEY, available INTEGER CHECK(available >= 0))")
    db.execute("CREATE TABLE inbox (event_id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE decision (order_id INTEGER PRIMARY KEY, state TEXT)")
    db.execute("CREATE TABLE outbox (order_id INTEGER, state TEXT, PRIMARY KEY(order_id, state))")
    with db:
        db.execute("INSERT INTO stock VALUES ('tea', 1)")
    return db


def quantities(db):
    available = db.execute("SELECT available FROM stock WHERE sku='tea'").fetchone()[0]
    reserved = db.execute("SELECT count(*) FROM decision WHERE state='RESERVED'").fetchone()[0]
    sold = db.execute("SELECT count(*) FROM decision WHERE state='COMMITTED'").fetchone()[0]
    return available, reserved, sold


def inventory(db):
    available, reserved, sold = quantities(db)
    holders = [str(order) for order, in db.execute(
        "SELECT order_id FROM decision WHERE state='RESERVED' ORDER BY order_id")]
    print("  свободно", available, "резерв", reserved, "продано", sold,
          "| заказы с резервом", ", ".join(holders) or "нет")
    return available + reserved + sold


def stale_reads(rows):
    if len(rows) < 2:
        raise ValueError("Для двух чтений нужны два заказа из attempts.csv")
    with closing(database()) as db:
        snapshots = [db.execute("SELECT available FROM stock").fetchone()[0] for _ in rows[:2]]
        for row, original in zip(rows, snapshots):
            with db:
                db.execute("UPDATE stock SET available=?", (original - 1,))
                db.execute("INSERT INTO decision VALUES (?, 'RESERVED')", (row["order_id"],))
            print("Запись заказа", row["order_id"], "| при чтении было", original)
            total = inventory(db)
        return total


def reserve(db, row):
    order = int(row["order_id"])
    assert row["sku"] == "tea" and int(row["quantity"]) == 1
    with db:
        inserted = db.execute("INSERT INTO inbox VALUES (?) ON CONFLICT DO NOTHING",
                              (row["event_id"],))
        if not inserted.rowcount:
            return "повтор event_id"
        # В этом опыте у каждого заказа только одна операция резервирования.
        created = db.execute("INSERT INTO decision VALUES (?, 'PENDING') ON CONFLICT DO NOTHING",
                             (order,))
        if not created.rowcount:
            return "повтор операции"
        changed = db.execute("UPDATE stock SET available=available-1 "
                             "WHERE sku='tea' AND available>=1")
        state = "RESERVED" if changed.rowcount else "REJECTED"
        db.execute("UPDATE decision SET state=? WHERE order_id=?", (state, order))
        db.execute("INSERT INTO outbox VALUES (?, ?)", (order, state))
        return state


def replay_reservation(first):
    print("Отдельный прогон R-100 до завершения резерва. Заказ 100, свободна одна упаковка")
    # Отправитель заново создал сообщение для той же операции. Файл не меняется.
    reissued = dict(first, event_id="e-3")
    steps = [
        (first, "RESERVED", ["e-1"]),
        (first, "повтор event_id", ["e-1"]),
        (reissued, "повтор операции", ["e-1", "e-3"]),
    ]
    with closing(database()) as db:
        for row, expected, expected_inbox in steps:
            result = reserve(db, row)
            inbox = [r[0] for r in db.execute("SELECT event_id FROM inbox ORDER BY event_id")]
            decisions = list(db.execute("SELECT order_id, state FROM decision"))
            events = list(db.execute("SELECT order_id, state FROM outbox"))
            available, reserved, sold = quantities(db)
            print(row["event_id"], result, "| Inbox", len(inbox), inbox,
                  "| решений", len(decisions), "| Outbox", len(events),
                  "| свободно", available, "резерв", reserved, "продано", sold)
            if result != expected or inbox != expected_inbox:
                raise AssertionError("Проверьте event_id и порядок проверок в reserve")
            if decisions != [(100, "RESERVED")] or events != decisions:
                raise AssertionError("Ожидается одно решение и одно событие RESERVED для заказа 100")
            if (available, reserved, sold) != (0, 1, 0):
                raise AssertionError("Упаковка должна оставаться в резерве")


def finish(db, order, final):
    assert final in ("COMMITTED", "RELEASED")
    with db:
        updated = db.execute("UPDATE decision SET state=? WHERE order_id=? AND state='RESERVED'",
                             (final, order))
        if updated.rowcount:
            if final == "RELEASED":
                db.execute("UPDATE stock SET available=available+1 WHERE sku='tea'")
            db.execute("INSERT INTO outbox VALUES (?, ?)", (order, final))


def safe_run(rows, final):
    db = database()
    winner = int(rows[0]["order_id"])
    print("Первый заказ", winner, "в конце", final)
    for row in rows:
        print("Получено", row["event_id"], "заказ", row["order_id"])
        result = reserve(db, row)
        print("Результат обработки", result)
        total = inventory(db)
        assert total == 1
    assert db.execute("SELECT order_id FROM decision WHERE state='RESERVED'").fetchall() == [(winner,)]
    assert db.execute("SELECT count(*) FROM decision WHERE state='REJECTED'").fetchone()[0] == 1
    for delivery in (1, 2):
        print("Команда", final, "доставка", delivery)
        finish(db, winner, final)
        total = inventory(db)
        assert total == 1
    # Старое событие попало к получателю уже после очистки журнала входящих.
    with db:
        db.execute("DELETE FROM inbox")
    print("После очистки Inbox повтор", rows[0]["event_id"])
    reserve(db, rows[0])
    total = inventory(db)
    assert total == 1
    assert db.execute("SELECT count(*) FROM outbox").fetchone()[0] == 3
    assert db.execute("SELECT state FROM decision WHERE order_id=?", (winner,)).fetchone()[0] == final
    db.close()


if __name__ == "__main__":
    with Path(__file__).with_name("attempts.csv").open(encoding="utf-8") as data:
        attempts = list(csv.DictReader(data))
    print("Два устаревших чтения")
    incorrect_total = stale_reads(attempts)
    assert incorrect_total == 2
    for ordering in (attempts, [attempts[1], attempts[0], attempts[2]]):
        for result in ("COMMITTED", "RELEASED"):
            safe_run(ordering, result)
    replay_reservation(attempts[0])
