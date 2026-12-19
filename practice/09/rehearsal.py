"""Модель совместного чтения и записи Orders. SQLite в памяти, соединение одно."""
import argparse
import sqlite3


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def setup(db, update_status=False):
    # В опыте один продавец и один покупатель, поэтому достаточно уникальности checkout_id.
    db.execute("""CREATE TABLE orders(id INTEGER PRIMARY KEY,
               checkout_id TEXT NOT NULL UNIQUE, total INTEGER NOT NULL, state TEXT NOT NULL)""")
    db.execute("CREATE TABLE outbox(id INTEGER PRIMARY KEY, kind TEXT)")
    db.execute("CREATE TABLE requests(key TEXT PRIMARY KEY, body TEXT, id INTEGER)")
    with db:
        state = "PENDING" if update_status else "CONFIRMED"
        db.executemany("INSERT INTO orders(id,checkout_id,total,state) VALUES(?,?,?,?)",
                       [(70, "c70", 15500, "CONFIRMED"), (71, "c71", 35900, state)])


def expand(db):
    with db:
        db.execute("BEGIN")
        db.execute("ALTER TABLE orders ADD COLUMN currency TEXT CHECK(currency='RUB')")
        # В SQLite триггер имитирует заполнение значения при записи из старого приложения.
        # В PostgreSQL для новых вставок можно отдельно задать DEFAULT после ADD COLUMN.
        for operation in ("INSERT", "UPDATE"):
            db.execute(f"""CREATE TRIGGER fill_{operation} AFTER {operation} ON orders
                     WHEN NEW.currency IS NULL
                     BEGIN
                         UPDATE orders SET currency='RUB' WHERE id=NEW.id;
                     END""")
        db.execute("CREATE TABLE progress(last_id INTEGER, upper_id INTEGER)")
        db.execute("INSERT INTO progress SELECT 0,max(id) FROM orders")


def current(db):
    return db.execute("SELECT last_id,upper_id FROM progress").fetchone()


def describe(db, stage):
    print(stage, "Курсор и граница", current(db))
    rows = list(db.execute("SELECT id,total,state,currency FROM orders ORDER BY id"))
    old, new = read(db, "v1"), read(db, "v2")
    check(len(rows) == len(old) == len(new), "Версии прочитали разное число заказов")
    print("   id total state currency в БД | валюта v1 | валюта v2")
    for row, v1, v2 in zip(rows, old, new):
        print("  ", *row, "|", v1[2], "|", v2[2])
        check(v1 == v2 == (row[0], row[1], "RUB"),
              f"Сверьте номер, сумму и валюту заказа {row[0]} на шаге {stage}")


def migrate_one(db, interrupt=False):
    with db:
        db.execute("BEGIN")
        lo, hi = current(db)
        row = db.execute("SELECT id FROM orders WHERE id>? AND id<=? ORDER BY id LIMIT 1",
                         (lo, hi)).fetchone()
        if row is None:
            return False
        db.execute("UPDATE orders SET currency='RUB' WHERE id=? AND currency IS NULL", row)
        db.execute("UPDATE progress SET last_id=?", row)
        if interrupt:
            raise InterruptedError("Остановка перед фиксацией")
        return True


def post(db, version, key, body):
    # Один и тот же покупатель, фиксированные цены каталога, повторы через минуту.
    # body содержит checkout_id, два количества и условный адрес.
    checkout, tea, strainer, address = body
    amount = tea * 15500 + strainer * 4900
    with db:
        db.execute("BEGIN")
        seen = db.execute("SELECT id,body FROM requests WHERE key=?", (key,)).fetchone()
        if seen:
            if seen[1] != repr(body):
                return 409, None
            return 201, f"/orders/{seen[0]}"
        if version == "v1":
            command = "INSERT INTO orders(checkout_id,total,state) VALUES(?,?,'PENDING')"
        elif version == "v2":
            command = "INSERT INTO orders(checkout_id,total,state,currency) VALUES(?,?,'PENDING','RUB')"
        else:
            raise ValueError(version)
        inserted = db.execute(command + " ON CONFLICT(checkout_id) DO NOTHING", (checkout, amount))
        if inserted.rowcount == 0:
            existing = db.execute("SELECT id FROM orders WHERE checkout_id=?", (checkout,)).fetchone()
            return 409, f"/orders/{existing[0]}"
        oid = inserted.lastrowid
        db.execute("INSERT INTO requests VALUES(?,?,?)", (key, repr(body), oid))
        db.execute("INSERT INTO outbox VALUES(?,'OrderCreated')", (oid,))
        return 201, f"/orders/{oid}"


def read(db, version):
    fields = {"v1": "total,'RUB'", "v2": "total,coalesce(currency,'RUB')"}
    return list(db.execute(f"SELECT id,{fields[version]} FROM orders ORDER BY id"))


def order_71(db):
    return db.execute("SELECT total,state,currency FROM orders WHERE id=71").fetchone()


def counts(db):
    return db.execute("SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM outbox)").fetchone()


def retry_after_rollback(db, key, body):
    orders_before, events_before = counts(db)
    status, location = post(db, "v1", key, body)
    orders_after, events_after = counts(db)
    new_orders = orders_after - orders_before
    new_events = events_after - events_before
    print("v1", body[0], key, "| HTTP", status, "| Location", location,
          "| прирост orders", new_orders, "| прирост Outbox", new_events)
    check((new_orders, new_events) == (0, 0), f"Повтор с ключом {key} изменил число заказов или событий")
    check(db.execute("SELECT state FROM orders WHERE id=73").fetchone() == ("PAYMENT_PENDING",),
          f"Повтор с ключом {key} изменил статус заказа 73")
    return status, location


def run(db, update_status=False):
    setup(db, update_status)
    expand(db)
    check(read(db, "v1") == read(db, "v2"), "Старая строка прочитана неверно")
    check(migrate_one(db), "Первый пакет пропущен")
    check(post(db, "v1", "k72", ("c72", 0, 1, "p2")) == (201, "/orders/72"), "Вставка v1")
    if update_status:
        # В отдельном опыте склад подтвердил резерв до начала второго пакета.
        check(order_71(db) == (35900, "PENDING", None), "Проверьте исходную строку 71")
        with db:
            db.execute("UPDATE orders SET state='RESERVED' WHERE id=71 AND state='PENDING'")
        check(order_71(db) == (35900, "RESERVED", "RUB"),
              "После изменения статуса из v1 проверьте состояние, сумму и триггер заполнения валюты")
    before = order_71(db)
    check(current(db) == (70, 71), "Ошибка прогресса перед вторым пакетом")
    describe(db, "До сбоя")
    try:
        migrate_one(db, interrupt=True)
    except InterruptedError:
        pass
    else:
        raise AssertionError("Не воспроизведено прерывание второго пакета")
    describe(db, "После прерванного пакета")
    check(current(db) == (70, 71), "Ошибка фиксации прогресса")
    check(order_71(db) == before, "После отката изменились уже сохранённые данные заказа 71")
    check(migrate_one(db) and not migrate_one(db), "Перезапуск должен завершить один пакет")
    check(current(db) == (71, 71), "Курсор не достиг границы снимка")
    check(order_71(db) == (before[0], before[1], "RUB"),
          "Повтор пакета должен сохранить сумму и статус заказа 71 и заполнить валюту")
    describe(db, "После перезапуска")
    # Принудительный повтор уже обработанного диапазона.
    with db:
        db.execute("UPDATE progress SET last_id=70")
    check(migrate_one(db), "Повтор не выполнился")
    check(order_71(db) == (before[0], before[1], "RUB"), "Повторный перенос изменил заказ 71")
    body = ("c73", 2, 1, "p3")
    original = post(db, "v2", "k73", body)
    check(original == (201, "/orders/73"), "Ошибка приёма v2")
    with db:
        db.execute("UPDATE orders SET state='RESERVED' WHERE id=73 AND state='PENDING'")
    with db:
        db.execute("UPDATE orders SET state='PAYMENT_PENDING' WHERE id=73 AND state='RESERVED'")
    same_key = retry_after_rollback(db, "k73", body)
    check(same_key == original, "Повтор с ключом k73 должен вернуть исходный ответ v2")
    new_key = retry_after_rollback(db, "new-key", body)
    check(new_key == (409, "/orders/73"),
          "При смене ключа оформление c73 должно по-прежнему указывать на заказ 73")
    describe(db, "После возврата v1")
    expected = [(70, 15500, "RUB"), (71, 35900, "RUB"), (72, 4900, "RUB"), (73, 35900, "RUB")]
    check(read(db, "v1") == read(db, "v2") == expected, "Суммы после отката")
    actual = list(db.execute("SELECT id,total,currency FROM orders ORDER BY id"))
    check(actual == expected, "Остались значения без валюты")
    events = list(db.execute("SELECT * FROM outbox ORDER BY id"))
    check(events == [(72, "OrderCreated"), (73, "OrderCreated")], "Проверьте Outbox")
    check(db.execute("SELECT count(*) FROM requests").fetchone() == (2,), "Проверьте ключи")
    print("События в Outbox", events)
    print("Проверены 4 заказа и 2 записи Outbox")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update-status", action="store_true",
                        help="в отдельном прогоне v1 обновляет статус заказа 71 между пакетами")
    args = parser.parse_args()
    database = sqlite3.connect(":memory:")
    try:
        run(database, update_status=args.update_status)
    finally:
        database.close()
