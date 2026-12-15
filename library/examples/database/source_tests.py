"""Проверки фрагментов уроков внутри временного кластера run.py."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


RAW = read("queries.json")
FIX = read("fixed_queries.json")
STEPS = read("session_examples.json")


def uid(i):
    return f"00000000-0000-0000-0000-{i:012d}"


def jdbc(name, key, index=0):
    # JDBC передаёт ? как параметры. Для серверного PREPARE используем $1, $2 и далее.
    params = iter(range(1, 20))
    query = re.sub(r"\?", lambda _: "$" + str(next(params)), RAW[key][index])
    return f"PREPARE {name} AS {query};\n"


def audit(lab):
    # В этом опыте все проводки включены с нулевого старта.
    lab.sql("CREATE SCHEMA exact84; SET search_path=exact84;")
    lab.load("ledger.sql")
    lab.load("transfer.sql")
    lab.sql(f"""
        INSERT INTO accounts (id,owner_id,type,currency,balance) VALUES
        ('{uid(1)}','{uid(11)}','USER','RUB',70),
        ('{uid(2)}','{uid(12)}','USER','RUB',10),
        ('{uid(3)}','{uid(11)}','USER','EUR',0),
        ('{uid(4)}',NULL,'PROVIDER_CLEARING','RUB',-80);
        INSERT INTO transactions(id,type,status,idempotency_key,initiator_id,request_hash)
        VALUES ('{uid(91)}','TOPUP','POSTED','start1','{uid(11)}','h1'),
               ('{uid(92)}','TOPUP','POSTED','start2','{uid(12)}','h2');
        INSERT INTO entries(transaction_id,account_id,amount,balance_after) VALUES
        ('{uid(91)}','{uid(4)}',-70,-70),('{uid(91)}','{uid(1)}',70,70),
        ('{uid(92)}','{uid(4)}',-10,-80),('{uid(92)}','{uid(2)}',10,10);
    """)
    execute = f"EXECUTE pay('{uid(11)}','{uid(1)}','{uid(2)}',50,'RUB','call-1');"
    first = lab.sql(jdbc("pay", "84.67") + execute)
    lab.test("84.67 Вызов из Java. Вернулся тот же ID", lab.sql(execute) == first, True)
    lab.test("84.71 Исходная и новая сверки. Все выборки пусты",
             (lab.sql(RAW["84.71"]), lab.sql(FIX["84.71"])), ("", ""))

    # Пара неправильных операций сохранила общий баланс RUB и EUR.
    lab.sql(f"""BEGIN;
        INSERT INTO transactions(id,type,status,idempotency_key,initiator_id,request_hash)
        VALUES ('{uid(93)}','TRANSFER','POSTED','x','{uid(11)}','x'),
               ('{uid(94)}','TRANSFER','POSTED','y','{uid(11)}','y');
        INSERT INTO entries(transaction_id,account_id,amount,balance_after) VALUES
        ('{uid(93)}','{uid(1)}',-5,15),('{uid(93)}','{uid(3)}',5,5),
        ('{uid(94)}','{uid(3)}',-5,0),('{uid(94)}','{uid(1)}',5,20);
    """)
    lab.test("84.71 Контрпример. Исходная сверка пропустила две ошибки", lab.sql(RAW["84.71"]), "")
    errors = lab.sql(FIX["84.71"]).splitlines()
    expected = [uid(93), uid(94), uid(93)+"|EUR|5", uid(93)+"|RUB|-5",
                uid(94)+"|EUR|-5", uid(94)+"|RUB|5"]
    lab.test("84.71 Обе операции и четыре ненулевых суммы по валюте", sorted(errors) == sorted(expected), True)
    lab.sql("ROLLBACK; BEGIN; UPDATE accounts SET balance=balance+1 WHERE id='" + uid(1) + "';")
    lab.test("84.71 Повреждение остатка", lab.sql(FIX["84.71"]), uid(1)+"|21|20")
    lab.sql(f"""ROLLBACK; BEGIN;
        INSERT INTO transactions(id,type,status,idempotency_key,initiator_id,request_hash,created_at)
        VALUES ('{uid(95)}','TOPUP','PENDING','p','{uid(11)}','p',now()-interval '16 minutes');
    """)
    lab.test("84.71 Просроченная операция", lab.sql(RAW["84.71"]).startswith(uid(95)+"|TOPUP|"), True)
    lab.sql(f"\\set tx_id '''{uid(95)}'''")
    topup = RAW["84.64"]
    lab.test("84.64 Первый вызов изменил строку, повтор пуст", (lab.sql(topup), lab.sql(topup)), (uid(95), ""))
    lab.test("84.71 Новая сверка нашла POSTED без проводок", lab.sql(FIX["84.71"]), uid(95)+"||")
    lab.sql("ROLLBACK; RESET search_path;")


def room_sql(lab, Session):
    for sql, patched in [(RAW["81.43"],False),(FIX["81.43"],True)]:
        schema = "booking_fixed" if patched else "booking_original"
        lab.sql(f"CREATE SCHEMA {schema}; SET search_path={schema},public;\n"+sql)

        def book(i, period, tenant=1, room=7):
            return f"""INSERT INTO {schema}.bookings(id,tenant_id,room_id,user_id,period)
            VALUES ('{uid(i)}','{uid(tenant)}','{uid(room)}','{uid(i+10)}','{period}')
            RETURNING status;"""

        def span(start, end):
            return f"[2026-05-10 {start}+00,2026-05-10 {end}+00)"

        first = book(21, span("10:00","11:00"))
        second = book(22, span("10:30","11:30"))
        name = "81.43 Правка" if patched else "81.43 Исходный DDL"
        lab.test(name + ". Пересечение", lab.race(first, second, error=("23P01","no_double_booking")),
                 ("ACTIVE", "23P01"))
        lab.test(name + ". Смежная бронь", lab.sql(book(23,span("11:00","12:00"))), "ACTIVE")
        lab.test(name + ". Другая комната", lab.sql(book(24,span("10:30","11:30"),room=8)), "ACTIVE")
        other = book(25,span("10:30","11:30"),tenant=2)
        if patched:
            lab.test(name + ". Другая компания", lab.sql(other), "ACTIVE")
        else:
            lab.test(name + ". Один номер комнаты в двух компаниях",
                     lab.reject(other, "23P01", "no_double_booking"), "23P01")
        for i, bad in enumerate(["empty","[2026-05-11,2026-05-12]","(,2026-05-12)","[2026-05-12,infinity)"]):
            query = book(30+i, bad, room=30+i)
            if patched:
                lab.test(name+" "+bad, lab.reject(query,"23514","valid_period"),"23514")
            else:
                lab.test(name+" пропускает "+bad, lab.sql(query),"ACTIVE")
        lab.sql("UPDATE bookings SET status='CANCELLED';")
        lab.test(name + ". После отмены", lab.sql(second), "ACTIVE")
        lab.sql("RESET search_path;")

    lab.sql("""CREATE TABLE jobs(id int PRIMARY KEY,type text,payload text,status text,run_at timestamptz);
               INSERT INTO jobs SELECT i,'mail','data','PENDING',now()-i*interval '1 second'
               FROM generate_series(1,25) i;
               INSERT INTO jobs VALUES (26,'mail','data','PENDING',now()+interval '1 day');""")
    for mode, source in [("Исходный SELECT", RAW), ("Выдача с UPDATE", FIX)]:
        with Session(lab.args) as a, Session(lab.args) as b:
            x = set(a.sql("BEGIN;\n"+source["81.51"]).splitlines())
            y = set(b.sql("BEGIN;\n"+source["81.51"]).splitlines())
            a.sql("COMMIT;")
            b.sql("COMMIT;")
        lab.test("81.51 " + mode, (len(x),len(y),len(x&y)), (20,5,0))
        left = lab.sql("SELECT count(*) FROM jobs WHERE status='PENDING' AND run_at<=now();")
        lab.test("81.51 Готовы к выдаче после COMMIT", left, "25" if source is RAW else "0")
