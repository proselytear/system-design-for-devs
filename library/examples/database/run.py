#!/usr/bin/env python3
"""Запуск PostgreSQL 14 и 17 на новых изолированных каталогах данных без TCP."""
import argparse
import io
import os
import shutil
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = "54821"
ROLE = "orders_lab"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
ENV.update({"LC_ALL": "C", "PGCLIENTENCODING": "UTF8", "PGCONNECT_TIMEOUT": "3"})


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def command(args):
    result = sp.run(args, text=True, capture_output=True, timeout=60, env=ENV)
    check(result.returncode == 0, f"{args[0]}\n{result.stderr}\n{result.stdout}")
    return result.stdout.strip()


@contextmanager
def cluster(binary):
    # На macOS длина имени сокета ограничена. Каталог создаёт mkdtemp с правами 0700.
    root = Path(tempfile.mkdtemp(prefix="orders-pg-", dir="/tmp")).resolve()
    data = root / "data"
    log = root / "server.log"
    ctl = [binary / "pg_ctl", "-D", data, "-w", "-t", "30"]
    try:
        version = command([binary / "postgres", "--version"])
        command([binary / "initdb", "-D", data, "-U", ROLE, "--locale=C", "-E", "UTF8",
                 "--auth-local=trust", "--auth-host=reject", "--no-sync"])
        opts = f"-c listen_addresses='' -k {root} -p {PORT} -c unix_socket_permissions=0700"
        try:
            command([*ctl, "-l", log, "-o", opts, "start"])
        except Exception:
            if log.exists():
                print(log.read_text(encoding="utf-8"))
            raise
        check((root / (".s.PGSQL." + PORT)).is_socket(), "Не найден частный сокет")
        args = [binary / "psql", "-XqAtw", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose",
                "-U", ROLE, "-h", root, "-p", PORT, "-d", "postgres"]
        identity = command([*args, "-c", """SELECT current_setting('data_directory'),
                          current_setting('listen_addresses'), inet_server_addr() IS NULL,
                          current_setting('server_version_num')::int/10000"""])
        directory, listen, local, major = identity.split("|")
        check(Path(directory).resolve() == data and listen == "" and local == "t",
              "Проверка изоляции не пройдена")
        check(major in ("14", "17"), "Используйте PostgreSQL 14 или 17")
        print(f"{version}. Частный сокет, TCP отключён")
        yield args, major
    finally:
        if (data / "postmaster.pid").exists():
            command([*ctl, "-m", "fast", "stop"])
        check(not (data / "postmaster.pid").exists(), f"Проверьте временный кластер {root}")
        shutil.rmtree(root)


class Session:
    def __init__(self, args):
        self.p = sp.Popen(args, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT,
                          text=True, encoding="utf-8", env=ENV)
        self.pid = int(self.sql("""
            SET statement_timeout = '10s';
            SET idle_in_transaction_session_timeout = '20s';
            SET client_min_messages = warning;
            SET timezone = 'UTC';
            SELECT pg_backend_pid();"""))

    def send(self, sql):
        self.p.stdin.write(sql + "\n\\echo __end__\n")
        self.p.stdin.flush()

    def receive(self, error=None):
        output = []
        for line in self.p.stdout:
            if line.strip() == "__end__":
                check(error is None, f"Ожидалась ошибка {error}. Получено {output}")
                return "\n".join(output)
            output.append(line.rstrip())
        text = "\n".join(output)
        check(error and self.p.wait(timeout=3) == 3 and all(token in text for token in error), text)
        return error[0]

    def sql(self, sql, error=None):
        self.send(sql)
        return self.receive(error)

    def close(self):
        if self.p.poll() is None:
            self.p.stdin.close()
            try:
                self.p.wait(timeout=4)
            except sp.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.p.stdout.close()
        if not self.p.stdin.closed:
            self.p.stdin.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class Lab:
    def __init__(self, args, monitor):
        self.args = args
        self.sql = monitor.sql
        self.count = 0

    def load(self, name):
        return self.sql((HERE / name).read_text(encoding="utf-8"))

    def test(self, label, actual, expected):
        check(actual == expected, f"{label}\nОжидалось {expected!r}, получено {actual!r}")
        self.count += 1
        print(f"PASS {self.count:02} {label} | {actual}")

    def reject(self, sql, *error):
        with Session(self.args) as s:
            return s.sql(sql, error)

    def race(self, first, second, *, finish="COMMIT", error=None):
        # Оба соединения открыты одновременно. Команда второй стороны отправлена без ожидания.
        with Session(self.args) as a, Session(self.args) as b:
            left = a.sql("BEGIN ISOLATION LEVEL READ COMMITTED;\n" + first)
            b.send("BEGIN ISOLATION LEVEL READ COMMITTED;\n" + second + "\nCOMMIT;")
            until = time.monotonic() + 5
            while self.sql(f"SELECT {a.pid} = ANY(pg_blocking_pids({b.pid}));") != "t":
                check(time.monotonic() < until and b.p.poll() is None,
                      f"Вторая сессия не дождалась первой\n{second}")
                time.sleep(0.01)
            a.sql(finish + ";")
            return left, b.receive(error)


def wallet(lab):
    for name in ("ledger.sql", "transfer.sql", "wallet.sql"):
        lab.load(name)

    def pay(units, key, src=1, dst=2, actor=11, currency="RUB"):
        def uid(i):
            return f"00000000-0000-0000-0000-{i:012d}"
        return (f"SELECT transfer('{uid(actor)}','{uid(src)}','{uid(dst)}',"
                f"{units},'{currency}','{key}');")

    def snapshot():
        return lab.sql("TABLE wallet_summary; TABLE wallet_audit;").replace("\n", "|")

    initial = "70,10,10,0|0|0|0|0|0|0|0"
    lab.test("Кошелёк. Старт", snapshot(), initial)
    params = "Проверьте параметры перевода"
    debit, credit = "Списание отклонено", "Зачисление отклонено"
    cases = [
        ("ноль", pay(0, "zero"), params),
        ("отрицательная сумма", pay(-1, "negative"), params),
        ("неизвестная сумма", pay("NULL", "null"), params),
        ("пустой ключ", pay(10, " "), params),
        ("один счёт", pay(10, "self", dst=1), params),
        ("ошибка кода валюты", pay(10, "ccy", currency="RU"), params),
        ("не хватает денег", pay(100, "low"), debit),
        ("чужой счёт", pay(10, "owner", actor=12), debit),
        ("нет счёта списания", pay(10, "missing", src=9), debit),
        ("нет получателя", pay(10, "missing_dst", dst=9), credit),
        ("валюты различаются", pay(10, "fx", dst=3), credit),
        ("получатель не USER", pay(10, "clearing", dst=4), credit),
    ]
    for label, sql, why in cases:
        state = lab.reject(sql, "P0001", why)
        lab.test("Отказ, " + label, (state, snapshot()), ("P0001", initial))
    lab.sql("ALTER TABLE outbox ADD CONSTRAINT forced_failure CHECK (false);")
    state = lab.reject(pay(10, "fault"), "23514", "forced_failure")
    lab.test("Ошибка Outbox после проводок. Откат", (state, snapshot()), ("23514", initial))
    lab.sql("ALTER TABLE outbox DROP CONSTRAINT forced_failure;")

    op, lost = lab.race(pay(50, "k1"), pay(50, "k2"), error=("P0001", debit))
    after = "20,60,10,0|1|2|1|0|0|0|0"
    lab.test("Два поручения по 50, отклонено второе", (lost, snapshot()), ("P0001", after))
    lab.test("История перевода",
             lab.sql("SELECT amount,balance_after FROM entries ORDER BY id;").splitlines(),
             ["-50|20", "50|60"])
    lab.test("Повтор после потери ответа", (lab.sql(pay(50, "k1")) == op, snapshot()), (True, after))
    conflict = lab.reject(pay(49, "k1"), "P0001", "Ключ уже использован")
    lab.test("Конфликт тела", (conflict, snapshot()), ("P0001", after))

    first, again = lab.race(pay(5, "k3"), pay(5, "k3"))
    lab.test("Два вызова с одним ключом", (first == again, snapshot()),
             (True, "15,65,10,0|2|4|2|0|0|0|0"))
    left, right = lab.race(pay(3, "k4"), pay(7, "k4", src=2, dst=1, actor=12))
    lab.test("Встречные переводы разных владельцев", (left != right, snapshot()),
             (True, "19,61,10,0|4|8|4|0|0|0|0"))
    lab.sql(pay(19, "last"))
    lab.test("Последние 19 списаны точно до нуля", snapshot(), "0,80,10,0|5|10|5|0|0|0|0")
    lab.test("Итог по валютам", lab.sql("SELECT currency,sum(balance) FROM accounts "
                                        "GROUP BY currency ORDER BY currency;").splitlines(),
             ["EUR|10", "RUB|80"])


def bookings(lab):
    lab.load("rooms.sql")

    def book(room, start, end):
        return f"""INSERT INTO bookings(room,starts_at,ends_at)
             VALUES ({room},'2026-05-10 {start}:00+00','2026-05-10 {end}:00+00')
             RETURNING room;"""

    maria, ilya = book(7, "10:00", "11:00"), book(7, "10:30", "11:30")
    lab.test("Комната 7. Конфликт интервалов после фиксации",
             lab.race(maria, ilya, error=("23P01", "bookings")), ("7", "23P01"))
    lab.test("Соседняя встреча в 11:00", lab.sql(book(7, "11:00", "12:00")), "7")
    lab.test("Другая комната", lab.sql(book(8, "10:30", "11:30")), "8")
    lab.test("Пустой интервал", lab.reject(book(9, "11:00", "11:00"), "23514", "bookings"), "23514")
    lab.sql("UPDATE bookings SET active=false WHERE room=7;")
    lab.test("Отменённые брони не мешают. Мария откатила транзакцию",
             lab.race(maria, ilya, finish="ROLLBACK"), ("7", "7"))
    lab.test("Итог, активные встречи в UTC",
             lab.sql("""SELECT room,to_char(starts_at,'HH24:MI'),to_char(ends_at,'HH24:MI')
                        FROM bookings WHERE active ORDER BY room;""").splitlines(),
             ["7|10:30|11:30", "8|10:30|11:30"])


def inventory(lab):
    lab.load("stock.sql")
    a = "SELECT reserve('event-1','R1');"
    b = "SELECT reserve('event-2','R2');"

    def snapshot():
        return lab.sql("TABLE stock_summary;")

    # Наглядный контрпример. В изолированной таблице обе записи используют устаревший результат чтения.
    lab.sql("CREATE TABLE unsafe AS SELECT * FROM stock; CREATE TABLE claims(buyer text);")
    with Session(lab.args) as x, Session(lab.args) as y:
        for s in (x, y):
            check(s.sql("BEGIN; SELECT available FROM unsafe;") == "1", "Нет последней упаковки")
        x.sql("UPDATE unsafe SET available=0; INSERT INTO claims VALUES ('A'); COMMIT;")
        y.sql("UPDATE unsafe SET available=0; INSERT INTO claims VALUES ('B'); COMMIT;")
    lab.test("Контрпример с устаревшим чтением. Один товар, два резерва",
             lab.sql("SELECT available,(SELECT count(*) FROM claims) FROM unsafe;"), "0|2")

    lab.sql("ALTER TABLE stock_outbox ADD CONSTRAINT cannot_publish CHECK(false);")
    state = lab.reject(a, "23514", "cannot_publish")
    lab.test("Откат остатка, Inbox и резерва после сбоя Outbox", (state, snapshot()), ("23514", "1|0||"))
    lab.sql("ALTER TABLE stock_outbox DROP CONSTRAINT cannot_publish;")
    lab.test("Последний товар. Первая транзакция отменена",
             lab.race(a, b, finish="ROLLBACK"), ("RESERVED", "RESERVED"))
    lab.test("Остался только второй резерв", snapshot(), "0|1|R2=RESERVED|R2=StockReserved")
    lab.sql("""TRUNCATE stock_inbox,reservations,stock_outbox;
               UPDATE stock SET available=1 WHERE sku='tea';""")
    lab.test("Последний товар. Первая транзакция зафиксирована",
             lab.race(a, b), ("RESERVED", "REJECTED"))
    lab.test("Товар и оба исхода", snapshot(),
             "0|2|R1=RESERVED,R2=REJECTED|R1=StockReserved,R2=StockRejected")

    # Две упаковки в наличии. Даже при достаточном остатке повтор не должен зарезервировать вторую.
    lab.sql("""TRUNCATE stock_inbox,reservations,stock_outbox;
               UPDATE stock SET available=2 WHERE sku='tea';""")
    lab.test("Повтор события одновременно с оригиналом", lab.race(a, a), ("RESERVED", "REPLAY"))
    lab.test("Новый event_id для того же резерва",
             lab.sql("SELECT reserve('event-3','R1');"), "SAME_RESERVATION")
    lab.test("После трёх доставок", snapshot(), "1|2|R1=RESERVED|R1=StockReserved")
    lab.test("Изменённый резерв со старым ID события",
             lab.reject("SELECT reserve('event-1','R3');", "P0001", "EVENT_MISMATCH"), "P0001")
    lab.sql("DELETE FROM stock_inbox WHERE event_id='event-1';")
    lab.test("После очистки старой метки Inbox", (lab.sql(a), snapshot()),
             ("SAME_RESERVATION", "1|2|R1=RESERVED|R1=StockReserved"))


def isolation(lab):
    for level in ("REPEATABLE READ", "SERIALIZABLE"):
        lab.sql("UPDATE duty SET present=true;")
        with Session(lab.args) as a, Session(lab.args) as b:
            for s in (a, b):
                seen = s.sql(f"BEGIN ISOLATION LEVEL {level}; SELECT count(*) FROM duty WHERE present;")
                check(seen == "2", "Обе транзакции должны видеть двух врачей")
            a.sql("UPDATE duty SET present=false WHERE doctor='A'; COMMIT;")
            decision = "UPDATE duty SET present=false WHERE doctor='B'; COMMIT;"
            if level == "REPEATABLE READ":
                b.sql(decision)
                lab.test("REPEATABLE READ. Перекос записи",
                         lab.sql("SELECT count(*) FROM duty WHERE present;"), "0")
            else:
                lab.test("SERIALIZABLE. Вторая транзакция отменена", b.sql(decision, ("40001",)), "40001")
                with Session(lab.args) as retry:
                    count = retry.sql("BEGIN ISOLATION LEVEL SERIALIZABLE; SELECT count(*) FROM duty WHERE present;")
                    if int(count) > 1:
                        retry.sql("UPDATE duty SET present=false WHERE doctor='B';")
                    retry.sql("COMMIT;")
                lab.test("Повтор всей транзакции оставил B на смене",
                         lab.sql("SELECT doctor FROM duty WHERE present;"), "B")


def orders(lab):
    lab.load("orders.sql")
    create = "SELECT take_order(71,'c71','k71','Depot 5',2);"
    invalid = "SELECT take_order(70,'c70','k70','Depot 5',0);"
    lab.test("Неверное количество отменяет заказ, ключ и задание",
             (lab.reject(invalid, "23514", "line_items"), lab.sql("TABLE order_counts;")),
             ("23514", "0|0|0|0"))
    lab.test("Первый заказ и повтор после потери ответа", (lab.sql(create), lab.sql(create)), ("71", "71"))
    lab.test("Заказ, позиции, ключ, OrderCreated", lab.sql("TABLE order_counts;"), "1|2|1|1")
    lab.test("Сверка суммы и адреса",
             lab.sql("""SELECT o.total,sum(i.quantity*i.price),o.shipping_address,o.status
                       FROM orders o JOIN line_items i ON i.order_id=o.id GROUP BY o.id;"""),
             "35900|35900|Depot 5|PENDING")
    lab.test("Конфликт тела при том же ключе",
             lab.reject(create.replace("Depot 5", "Depot 6"), "P0001", "KEY_PAYLOAD_MISMATCH"), "P0001")
    lab.sql("DELETE FROM receipts;")
    duplicate = "SELECT take_order(72,'c71','k72','Depot 5',2);"
    lab.test("Оформление после удаления ключа",
             (lab.reject(duplicate, "23505", "customer_id_checkout_id"), lab.sql("TABLE order_counts;")),
             ("23505", "1|2|0|1"))

    # Независимый пример для уже подтверждённого заказа.
    mail = "SELECT receive_confirmation('event-100','OrderConfirmed 100');"
    counts = "SELECT (SELECT count(*) FROM inbox_messages),count(*),count(sent_at) FROM mail_jobs;"
    lab.test("Ошибка записи письма откатывает Inbox",
             (lab.reject("SELECT receive_confirmation('event-100',NULL);", "23502", "mail_jobs", "payload"),
              lab.sql(counts)), ("23502", "0|0|0"))
    lab.test("Параллельная доставка одного подтверждения", lab.race(mail, mail), ("QUEUED", "REPLAY"))
    lab.test("Один Inbox, одно задание, отправок нет", lab.sql(counts), "1|1|0")


def migration(lab):
    lab.test("Объём снимка из задачи, пакеты по 10 000",
             lab.sql("SELECT ceil(200000000::numeric/10000);"), "20000")
    # Здесь 10 001 исходная строка. Достаточно для полной и неполной порций.
    lab.sql("""INSERT INTO orders(id,customer_id,checkout_id,total,shipping_address)
               SELECT id,'u7','checkout-'||id,100+id,'old-'||id
               FROM generate_series(101,10100) AS n(id);""")
    lab.test("До расширения новая колонка отсутствует",
             lab.reject("SELECT total_amount FROM orders;", "42703", "total_amount"), "42703")
    lab.load("expand.sql")
    lab.test("Исходный снимок до миграции", lab.sql("TABLE migration_audit;"), "10001|10001|10001")
    read_new = """SELECT coalesce(total_amount,total),coalesce(currency,'RUB'),
                  coalesce(a.address,shipping_address)
                  FROM orders o LEFT JOIN order_addresses a ON a.order_id=o.id WHERE o.id="""
    lab.test("Переходное чтение неперенесённого заказа", lab.sql(read_new+"71;"), "35900|RUB|Depot 5")
    insert_old = """INSERT INTO orders(id,customer_id,checkout_id,total,shipping_address)
                    VALUES(20001,'u7','c20001',555,'Old writer');"""
    insert_new = """INSERT INTO orders(id,customer_id,checkout_id,total,shipping_address,currency)
                    VALUES(20002,'u7','c20002',777,'New writer','RUB');"""
    lab.sql(insert_old + insert_new)
    lab.test("Старая запись читается новой версией", lab.sql(read_new+"20001;"), "555|RUB|Old writer")
    lab.test("Новая запись читается старой версией",
             lab.sql("SELECT total, shipping_address FROM orders WHERE id=20002;"), "777|New writer")
    lab.test("Явный NULL не получает значение по умолчанию",
             lab.reject(insert_new.replace("20002", "20003").replace("'RUB'", "NULL"),
                        "23514", "currency_required"), "23514")

    first_packet = "SELECT migrate_batch(10000);"
    lab.test("Пробная порция с откатом", lab.sql("BEGIN;"+first_packet+"ROLLBACK;"), "10000")
    lab.test("Откат вернул исходные поля и курсор",
             lab.sql("SELECT m.*,p.last_id FROM migration_audit m CROSS JOIN progress p;"), "10001|10001|10001|0")
    update_old = """UPDATE orders SET total=901,shipping_address='Updated'
                    WHERE id=101 RETURNING id;"""
    lab.test("Параллельная правка старой версии и первая порция",
             lab.race(update_old, first_packet), ("101", "10000"))
    lab.test("Правка не потерялась при миграции", lab.sql(read_new+"101;"), "901|RUB|Updated")
    lab.test("Последняя порция и повтор", lab.sql(first_packet + first_packet).splitlines(), ["1", "0"])
    lab.test("После обработки всех строк", lab.sql("TABLE migration_audit;"), "0|0|0")
    lab.sql("UPDATE progress SET last_id=0;")
    lab.test("Повторный обход заполненных записей",
             lab.sql(first_packet + first_packet + "TABLE migration_audit;").splitlines(),
             ["10000", "1", "0|0|0"])
    lab.test("Суммы и адреса для новых и старых заказов",
             lab.sql("SELECT count(*),sum(total),sum(total_amount),count(currency) FROM orders;"),
             "10003|52042932|52042932|10003")
    lab.load("contract.sql")
    lab.sql("""BEGIN;
        INSERT INTO orders(id,customer_id,checkout_id,total_amount,currency)
        VALUES(20003,'u7','c20003',999,'RUB');
        INSERT INTO order_addresses VALUES(20003,'Final writer'); COMMIT;""")
    lab.test("Новая схема после переключения",
             lab.sql("""SELECT id,total_amount,currency,address FROM orders JOIN order_addresses
                        ON id=order_id WHERE id IN (71,101,20003) ORDER BY id;""").splitlines(),
             ["71|35900|RUB|Depot 5", "101|901|RUB|Updated", "20003|999|RUB|Final writer"])
    lab.test("Старое приложение после удаления total",
             lab.reject("SELECT total FROM orders;", "42703", "total"), "42703")
    lab.test("Прежний адрес удалён из таблицы заказов",
             lab.reject("SELECT shipping_address FROM orders;", "42703", "shipping_address"), "42703")


def suite(lab):
    from source_tests import audit, room_sql
    from fragments import statements, examples, rls
    lab.test("Сокет PostgreSQL", lab.sql("SELECT inet_client_addr() IS NULL;"), "t")
    wallet(lab)
    bookings(lab)
    inventory(lab)
    isolation(lab)
    orders(lab)
    migration(lab)
    audit(lab)
    room_sql(lab, Session)
    statements(lab)
    examples(lab, Session)
    rls(lab)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, action="append", help="Каталог с initdb, pg_ctl, postgres и psql")
    parser.add_argument("--save-logs", action="store_true", help="Заменить протоколы после успешного запуска")
    options = parser.parse_args()
    for binary in options.bin or [Path(f"/opt/homebrew/opt/postgresql@{v}/bin") for v in (14, 17)]:
        log = io.StringIO()
        try:
            with redirect_stdout(log):
                with cluster(binary.resolve()) as (args, major), Session(args) as monitor:
                    lab = Lab(args, monitor)
                    suite(lab)
                print(f"Итого {lab.count} проверок. Временный кластер остановлен и удалён.")
        finally:
            print(log.getvalue(), end="")
        if options.save_logs:
            (HERE / f"postgres-{major}.log").write_text(log.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    main()
