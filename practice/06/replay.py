"""Модель повторного приёма события и отправки одного письма."""
import csv
import sqlite3
from pathlib import Path


def accept(db, event_id, job_id, order_id):
    with db:
        inserted = db.execute(
            "INSERT INTO inbox VALUES (?, ?) ON CONFLICT DO NOTHING",
            ("Notifications", event_id)
        )
        if inserted.rowcount:
            db.execute("INSERT INTO jobs VALUES (?, ?, NULL)", (job_id, order_id))


def run(scenario, rows, external_key):
    stop_after_gateway = any(row["action"] == "StopBeforeReceipt" for row in rows)
    saved = next(row for row in rows if row["action"] == "CommitInboxAndJob")
    event_id = saved["event_id"]
    job_id = saved["job_id"]
    order_id = int(saved["order_id"])
    if not all(row["event_id"] == event_id and int(row["order_id"]) == order_id for row in rows):
        raise ValueError("В прогоне ожидается одно исходное событие для одного заказа")
    print("Прогон", scenario)
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE inbox (consumer TEXT, event TEXT, PRIMARY KEY(consumer, event))")
    db.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, order_id INTEGER UNIQUE, receipt TEXT)")
    accept(db, event_id, job_id, order_id)
    if not stop_after_gateway:
        # Перезапуск до подтверждения сообщения брокеру.
        redelivery = next(row for row in rows if row["action"] == "Redeliver")
        accept(db, redelivery["event_id"], job_id, order_id)
    received, calls = {}, 0
    for attempt in (1, 2):
        pending = db.execute("SELECT id FROM jobs WHERE receipt IS NULL").fetchone()
        if not pending:
            break
        job_id = pending[0]
        calls += 1
        key = job_id if external_key else (job_id, attempt)
        fresh = key not in received
        receipt = received.setdefault(key, len(received) + 1)
        print(f"  {scenario}.{attempt} event_id={event_id} job_id={job_id} "
              f"receipt={scenario}-r{receipt}", "принято новое письмо" if fresh else "вернулась прежняя квитанция")
        if stop_after_gateway and attempt == 1:
            # Ответ получен, квитанцию сохранить не успели.
            continue
        with db:
            db.execute("UPDATE jobs SET receipt = ? WHERE id = ?", (receipt, job_id))
    jobs = db.execute("SELECT count(*) FROM jobs").fetchone()[0]
    assert db.execute("SELECT count(*) FROM inbox").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM jobs WHERE receipt IS NULL").fetchone()[0] == 0
    db.close()
    print("Сбой", "после отправки" if stop_after_gateway else "до ACK",
          "ключ шлюза", external_key, "заданий", jobs, "вызовов", calls,
          "принято писем", len(received))
    return jobs, calls, len(received)


if __name__ == "__main__":
    with Path(__file__).with_name("delivery.csv").open(encoding="utf-8-sig") as src:
        rows = list(csv.DictReader(src))
    first = [row for row in rows if row["run"] == "1"]
    second = [row for row in rows if row["run"] == "2"]
    results = [run("A", first, True), run("B", second, True), run("C", second, False)]
    assert results == [(1, 1, 1), (1, 2, 1), (1, 2, 2)]
