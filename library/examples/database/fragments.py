"""Запросы отдельных уроков с заранее подготовленными таблицами."""
from source_tests import RAW, STEPS, uid, jdbc


def statements(lab):
    lab.sql("""CREATE SCHEMA exact47; SET search_path=exact47;
            CREATE TABLE cities(id int PRIMARY KEY,name text,region_id int);
            INSERT INTO cities VALUES(1,'Москва',77);""")
    lab.test("47.46 Чтение города", lab.sql(RAW["47.46"]), "Москва|77")
    lab.sql("CREATE SCHEMA exact55; SET search_path=exact55; CREATE TABLE users(id uuid PRIMARY KEY,email text);")
    lab.sql(RAW["55.52"])
    lab.sql(RAW["55.54"])
    lab.sql(jdbc("new_user","55.29")+jdbc("new_event","55.29",1)+
            jdbc("batch","55.31")+jdbc("mark","55.31",1)+
            jdbc("remember","55.40")+jdbc("mail","55.40",1))
    lab.sql(f"""BEGIN;
        EXECUTE new_user('{uid(1)}','u@example.org');
        EXECUTE new_event('{uid(2)}','registration');
        COMMIT;""")
    lab.test("55.29 и 55.31 До отметки о публикации",
             lab.sql("EXECUTE batch;"), uid(2)+"|registration")
    lab.test("55.31 После отметки", lab.sql(f"EXECUTE mark('{uid(2)}'); EXECUTE batch;"), "")
    lab.sql(f"BEGIN; EXECUTE remember('{uid(2)}'); EXECUTE mail('{uid(2)}','registration'); COMMIT;")
    repeated = lab.sql(f"EXECUTE remember('{uid(2)}');\nSELECT :ROW_COUNT,(SELECT count(*) FROM mail_jobs);")
    lab.test("55.40 Повтор не создаёт второе задание", repeated,"0|1")
    lab.sql("""CREATE SCHEMA exact57; SET search_path=exact57;
            CREATE TABLE orders(id uuid PRIMARY KEY, client_id uuid NOT NULL, idem_key text NOT NULL,
                                body jsonb NOT NULL, UNIQUE(client_id,idem_key));
            CREATE TABLE inbox(event_id uuid PRIMARY KEY);
            CREATE TABLE order_projection(order_id uuid PRIMARY KEY);""")
    lab.sql(jdbc("place_order","57.32")+jdbc("lookup_order","57.32",1)+
            jdbc("new_inbox","57.36")+jdbc("project_order","57.36",1))
    lab.sql(f"""EXECUTE place_order('{uid(1)}','{uid(7)}','k','{{"x":1}}');
                EXECUTE place_order('{uid(2)}','{uid(7)}','k','{{"x":2}}');""")
    lab.test("57.32 Тот же JSON и конфликтующий JSON",
       lab.sql(f"""EXECUTE lookup_order('{{"x": 1}}','{uid(7)}','k');
                   EXECUTE lookup_order('{{"x": 2}}','{uid(7)}','k');""").splitlines(),
       [uid(1)+"|t",uid(1)+"|f"])
    lab.sql(f"BEGIN; EXECUTE new_inbox('{uid(2)}'); EXECUTE project_order('{uid(1)}'); COMMIT;")
    repeated = lab.sql(f"EXECUTE new_inbox('{uid(2)}');\nSELECT :ROW_COUNT,(SELECT count(*) FROM order_projection);")
    lab.test("57.36 Повтор события не создаёт второй проекции", repeated, "0|1")
    lab.sql("RESET search_path;")


def examples(lab, Session):
    lab.sql("""CREATE SCHEMA exact58; SET search_path=exact58;
        CREATE TABLE accounts(id int PRIMARY KEY, balance int NOT NULL);
        INSERT INTO accounts VALUES (1,1000);
        CREATE TABLE transactions(id bigserial PRIMARY KEY, account_id int, amount int);
        INSERT INTO transactions(account_id,amount) VALUES(1,100),(1,50);
        CREATE TABLE oncall(doctor text PRIMARY KEY, on_duty bool);
        INSERT INTO oncall VALUES ('Alice',true),('Bob',true);""")
    with Session(lab.args) as a, Session(lab.args) as b:
        for s in (a,b):
            s.sql("SET search_path=exact58;")
        for replacement, final in [("1100","1100"),("balance + 100","1200")]:
            lab.sql("UPDATE accounts SET balance=1000 WHERE id=1;")
            one = RAW["58.48"].replace("1100",replacement).split("--",1)
            two = RAW["58.50"].replace("1100",replacement).split("--",1)
            lab.test("58.48 и 58.50 Прочитали один остаток", (a.sql(one[0]),b.sql(two[0])), ("1000","1000"))
            a.sql("--"+one[1])
            lab.test("58.50 После обоих обновлений", b.sql("--"+two[1]), final)

        lab.sql("UPDATE accounts SET balance=100 WHERE id=1;")
        lab.test("58.109 до 58.111 Новое чтение при Read Committed",
                 (a.sql(STEPS["58.109"]), b.sql(STEPS["58.110"]), a.sql(STEPS["58.111"])), ("100","","150"))
        lab.test("58.117 до 58.119 Неизменный снимок при Repeatable Read",
                 (a.sql(STEPS["58.117"]), b.sql(STEPS["58.118"]), a.sql(STEPS["58.119"])),
                 ("150\n2","","150\n2"))
        lab.test("58.119 Вне снимка", lab.sql("SELECT balance,(SELECT count(*) FROM transactions) FROM accounts;"),
                 "200|3")
        lab.test("58.126 и 58.127 Оба врача видят двоих", (a.sql(STEPS["58.126"]),b.sql(STEPS["58.127"])),
                 ("2","2"))
        before, after = STEPS["58.128"].split("-- Затем")
        a.sql(before)
        lab.test("58.128 Отказ при фиксации", b.sql("-- Затем"+after, ("40001",)), "40001")
        lab.test("58.128 На смене один врач", lab.sql("SELECT doctor FROM oncall WHERE on_duty;"),"Bob")
    lab.sql("RESET search_path;")


def rls(lab):
    tenant_a = "7f3c2a10-5b1e-4e7a-9a59-0d2f8f1c6b11"
    tenant_b = uid(72)
    lab.sql(f"""CREATE SCHEMA exact71; SET search_path=exact71;
        CREATE ROLE demo_reader NOSUPERUSER NOBYPASSRLS;
        CREATE TABLE orders(tenant_id uuid NOT NULL,id int,amount int,PRIMARY KEY(tenant_id,id));
        INSERT INTO orders VALUES ('{tenant_a}',42,100),('{tenant_b}',42,200);
        GRANT USAGE ON SCHEMA exact71 TO demo_reader;
        GRANT SELECT, INSERT, UPDATE ON orders TO demo_reader;""")
    ddl, setting = RAW["71.51"].split("SET LOCAL")
    setting = "SET LOCAL"+setting
    lab.sql(ddl)
    role = "SET search_path=exact71; SET ROLE demo_reader;\n"
    select = "SELECT amount FROM orders WHERE id=42;"
    lab.test("71.51 У продавца A свой заказ 42",
             lab.sql(role+"BEGIN;\n"+setting+select+" COMMIT;"), "100")
    lab.test("71.51 В том же соединении у B другой заказ 42",
             lab.sql("BEGIN;\n"+setting.replace(tenant_a,tenant_b)+select+" COMMIT;"), "200")
    lab.sql("RESET ROLE; RESET search_path;")
    lab.test("71.51 В новом соединении контекста нет",
             lab.reject(role+select, "42704", "app.tenant_id"), "42704")
    lab.test("71.51 Роль A не может записать строку за B",
             lab.reject(role+"BEGIN;\n"+setting+
                        f"INSERT INTO orders VALUES('{tenant_b}',43,700);", "42501", "orders"), "42501")
