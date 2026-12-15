"""Учебные данные для пяти проверок изоляции. Все значения вымышлены."""
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    sub: str
    tenant: str
    role: str
    scopes: tuple


SA = Principal("sA", "A", "staff", ("orders.read",))
SB = Principal("sB", "B", "staff", ("orders.read",))
CA = Principal("c7", "A", "buyer", ("orders.read", "orders.create"))
CB = Principal("c7", "B", "buyer", ("orders.read", "orders.create"))
OTHER = Principal("c8", "A", "buyer", ("orders.read",))
MEMBERS = {(p.tenant, p.sub, p.role) for p in (SA, SB, CA, CB, OTHER)}

# Один товар в двух магазинах. Цена в копейках берётся из каталога продавца.
CATALOG = {("A", "tea"): 15500, ("B", "tea"): 4900}
BODY = ("offer-8", "tea", 1, "point-17")
KEY = "request-8"


class Lab:
    """Последовательная модель с одним физическим соединением."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.active = None
        self.cache = {}
        self.reads = 0
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("""CREATE TABLE orders(
            tenant TEXT NOT NULL, id INTEGER NOT NULL, buyer TEXT NOT NULL,
            checkout TEXT NOT NULL, total INTEGER NOT NULL, state TEXT NOT NULL,
            PRIMARY KEY(tenant,id), UNIQUE(tenant,buyer,checkout))""")
        self.db.execute("""CREATE TABLE requests(
            tenant TEXT NOT NULL, buyer TEXT NOT NULL, key TEXT NOT NULL,
            body TEXT NOT NULL, created INTEGER NOT NULL, id INTEGER NOT NULL,
            PRIMARY KEY(tenant,buyer,key),
            FOREIGN KEY(tenant,id) REFERENCES orders(tenant,id))""")
        self.db.execute("""CREATE TABLE outbox(
            tenant TEXT NOT NULL, id INTEGER NOT NULL, kind TEXT NOT NULL,
            PRIMARY KEY(tenant,id,kind),
            FOREIGN KEY(tenant,id) REFERENCES orders(tenant,id))""")
        self.db.execute("""CREATE TABLE inbox(
            tenant TEXT NOT NULL, producer TEXT NOT NULL, subscriber TEXT NOT NULL,
            event TEXT NOT NULL, PRIMARY KEY(tenant,producer,subscriber,event))""")
        self.db.execute("""CREATE TABLE effects(
            tenant TEXT NOT NULL, id INTEGER NOT NULL,
            FOREIGN KEY(tenant,id) REFERENCES orders(tenant,id))""")
        with self.db:
            self.db.executemany("INSERT INTO orders VALUES(?,42,'c7','offer-7',?,'PENDING')",
                                [("A", 15500), ("B", 4900)])

    def snapshot(self, shop):
        """Состояние для сверки. В обход тестируемого API исключительно в тестах."""
        return {name: list(self.db.execute("SELECT * FROM " + name +
                                          " WHERE tenant=? ORDER BY rowid", (shop,)))
                for name in ("orders", "requests", "outbox", "inbox", "effects")}

    def connection_id(self):
        return id(self.db)

    def close(self):
        self.db.close()
