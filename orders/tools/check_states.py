"""Учебные проверки Orders. Из каталога orders запустите python3 tools/check_states.py"""
import hashlib
import itertools
import json
import sqlite3
import unittest
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple


DAY = 24 * 60 * 60
DOC = Path(__file__).resolve().parents[1] / "docs" / "requirements" / "domain.md"


def fingerprint(body):
    """Вход уже проверен по схеме. В массивах порядок элементов сохраняется."""
    data = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class Orders:
    """Приём заказов одним процессом. Локальные номера магазинов могут совпасть."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.numbers = defaultdict(lambda: itertools.count(42))
        self.busy = {}
        self.db.execute("""CREATE TABLE orders (
            tenant_id TEXT NOT NULL, customer_id TEXT NOT NULL, id INTEGER NOT NULL,
            checkout_id TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL,
            PRIMARY KEY (tenant_id, id), UNIQUE (tenant_id, customer_id, checkout_id))""")
        self.db.execute("""CREATE TABLE receipts (
            tenant_id TEXT NOT NULL, subject_id TEXT NOT NULL,
            operation TEXT NOT NULL, idempotency_key TEXT NOT NULL,
            digest TEXT NOT NULL, issued INTEGER NOT NULL, location TEXT NOT NULL, response TEXT NOT NULL,
            PRIMARY KEY (tenant_id, subject_id, operation, idempotency_key))""")
        self.db.execute("""CREATE TABLE outbox (
            tenant_id TEXT NOT NULL, order_id INTEGER NOT NULL, event TEXT NOT NULL,
            PRIMARY KEY (tenant_id, order_id, event))""")

    @contextmanager
    def processing(self, scope, digest):
        # Занятый ключ моделирует первый запрос до появления сохранённого ответа.
        self.busy[scope] = digest
        try:
            yield
        finally:
            del self.busy[scope]

    def checkout(self, tenant_id, customer_id, checkout_id):
        row = self.db.execute(
            "SELECT id FROM orders WHERE tenant_id=? AND customer_id=? AND checkout_id=?",
            (tenant_id, customer_id, checkout_id)).fetchone()
        return row[0] if row else None

    def get(self, tenant_id, customer_id, order_id):
        row = self.db.execute(
            "SELECT status FROM orders WHERE tenant_id=? AND customer_id=? AND id=?",
            (tenant_id, customer_id, order_id)).fetchone()
        return (200, row[0]) if row else (404, None)

    def post(self, tenant_id, customer_id, key, body, now, crash=False):
        subject_id = customer_id  # Покупатель действует от своего имени.
        scope = (tenant_id, subject_id, "POST /orders", key)
        digest = fingerprint(body)
        if scope in self.busy:
            code = "REQUEST_IN_PROGRESS" if self.busy[scope] == digest else "KEY_PAYLOAD_MISMATCH"
            return 409, code

        with self.processing(scope, digest), self.db:
            row = self.db.execute("""SELECT digest, issued, location, response FROM receipts
                WHERE tenant_id=? AND subject_id=? AND operation=? AND idempotency_key=?""", scope).fetchone()
            if row and now < row[1] + DAY:
                if row[0] != digest:
                    return 409, "KEY_PAYLOAD_MISMATCH"
                return 201, row[2], json.loads(row[3])

            old = self.checkout(tenant_id, customer_id, body["checkout_id"])
            if old is not None:
                return 409, "CHECKOUT_EXISTS", f"/orders/{old}"

            order_id = next(self.numbers[tenant_id])
            location = f"/orders/{order_id}"
            response = {"order_id": order_id, "status": "PENDING"}
            self.db.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, 'PENDING')",
                            (tenant_id, customer_id, order_id, body["checkout_id"], json.dumps(body)))
            if row:
                self.db.execute("""DELETE FROM receipts WHERE tenant_id=? AND subject_id=?
                    AND operation=? AND idempotency_key=?""", scope)
            self.db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (*scope, digest, now, location, json.dumps(response)))
            self.db.execute("INSERT INTO outbox VALUES (?, ?, 'OrderCreated')", (tenant_id, order_id))
            if crash:
                raise RuntimeError("Сбой до COMMIT")
        return 201, location, response


class State(NamedTuple):
    order: str
    inventory: str
    payment: str = ""
    phase: str = ""


# Снимок после обработки факта, а не общая транзакция трёх сервисов.
NEW = State("PENDING", "PENDING")
NO_STOCK = State("CANCELLED", "REJECTED")
RESERVED = State("RESERVED", "RESERVED")
AUTH = State("PAYMENT_PENDING", "RESERVED", "PENDING", "authorize")
HOLD = State("PAYMENT_PENDING", "RESERVED", "AUTHORIZED")
CAPTURE = HOLD._replace(phase="capture")
PAID = State("PAYMENT_PENDING", "RESERVED", "CAPTURED")
DONE = State("CONFIRMED", "COMMITTED", "CAPTURED")
DECLINED = State("COMPENSATION_PENDING", "RESERVED", "DECLINED")
VOID = State("COMPENSATION_PENDING", "RESERVED", "AUTHORIZED", "void")
VOIDED = State("COMPENSATION_PENDING", "RESERVED", "VOIDED")
CANCEL = State("CANCELLED", "RELEASED", "DECLINED")
CANCEL_AFTER_HOLD = State("CANCELLED", "RELEASED", "VOIDED")

STEPS = {
    NEW: {"reserve": RESERVED, "reject": NO_STOCK},
    RESERVED: {"authorize": AUTH},
    AUTH: {"authorized": HOLD, "declined": DECLINED},
    HOLD: {"capture": CAPTURE},
    CAPTURE: {"captured": PAID, "capture_refused": VOID},
    PAID: {"commit": DONE},
    DECLINED: {"release": CANCEL},
    VOID: {"voided": VOIDED},
    VOIDED: {"release": CANCEL_AFTER_HOLD},
}

# После таймаута разрешены только результаты сверки той же фазы.
for waiting in (AUTH, CAPTURE, VOID):
    unknown = waiting._replace(payment="UNKNOWN")
    STEPS[unknown] = STEPS[waiting].copy()
    STEPS[waiting]["timeout"] = unknown


class Saga:
    """Один заказ, один резерв, одна попытка. Внешние вызовы заменены событиями."""

    def __init__(self, tenant_id="A", order=42, attempt="a8", amount=31000):
        self.identity = (tenant_id, order, attempt)
        self.amount = amount
        self.state = NEW
        self.seen = {}
        self.sent = {}
        self.notifications = []

    def apply(self, action, event_id=None, identity=None):
        if identity is not None and identity != self.identity:
            raise ValueError("Чужая операция")
        if event_id is not None and event_id in self.seen:
            if self.seen[event_id] != action:
                raise ValueError("Изменилось содержание события")
            return False
        target = STEPS.get(self.state, {}).get(action)
        if target is None:
            raise ValueError(f"Недопустимый переход из {self.state} по {action}")
        if event_id is not None:
            self.seen[event_id] = action
        self.state = target
        if target.order in ("CONFIRMED", "CANCELLED"):
            self.notifications.append(target.order)
        return True

    def send(self, phase, amount):
        """Для одной попытки ключ команды включает фазу. Сумма зафиксирована."""
        key = (*self.identity, phase)
        if phase not in ("authorize", "capture") or amount != self.amount:
            raise ValueError("Проверьте фазу и сумму")
        if key in self.sent:
            return False
        self.apply(phase)
        self.sent[key] = amount
        return True


def outcome(payment, age_ms, observed_ms=None):
    """Итог относительно среза М11. Время дано от старта одной попытки."""
    if age_ms < 30000:
        return "TOO_EARLY"
    if payment not in ("CAPTURED", "DECLINED", "VOIDED") or observed_ms is None:
        return "OPEN"
    if observed_ms > age_ms:
        return "OPEN"
    return "ON_TIME" if observed_ms <= 30000 else "LATE"


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.api = Orders()
        self.addCleanup(self.api.db.close)
        # Обе JSON-вставки берём прямо из контракта.
        samples = DOC.read_text(encoding="utf-8").split("```json\n")[1:]
        self.body, self.response = [json.loads(s.split("```")[0]) for s in samples]
        self.assertEqual(set(self.body), {"checkout_id", "items", "shipping_address"})
        self.assertTrue(self.body["shipping_address"].strip())
        self.changed = dict(self.body, items=[{"sku": "tea", "quantity": 3}])

    def counts(self):
        return tuple(self.api.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("orders", "receipts", "outbox"))

    def test_rollback_all_three_writes(self):
        with self.assertRaises(RuntimeError):
            self.api.post("A", "u", "k", self.body, 0, crash=True)
        self.assertEqual(self.counts(), (0, 0, 0))
        self.assertEqual(self.api.post("A", "u", "k", self.body, 1)[0], 201)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_lost_response_and_current_read(self):
        first = self.api.post("A", "u", "k", self.body, 0)
        self.assertEqual(first, (201, "/orders/42", self.response))
        self.assertEqual(self.api.get("A", "u", 42), (200, "PENDING"))
        # Пока клиент ждал повторной отправки, обработка заказа успела завершиться.
        saga = Saga()
        saga.apply("reserve")
        saga.send("authorize", saga.amount)
        saga.apply("authorized")
        saga.send("capture", saga.amount)
        saga.apply("captured")
        saga.apply("commit")
        with self.api.db:
            self.api.db.execute("UPDATE orders SET status=? WHERE tenant_id='A' AND id=42",
                                (saga.state.order,))
        reordered = dict(reversed(list(self.body.items())))
        self.assertEqual(self.api.post("A", "u", "k", reordered, DAY - 1), first)
        self.assertEqual(self.api.get("A", "u", 42), (200, "CONFIRMED"))
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_busy_and_changed_body_are_distinct(self):
        with self.api.processing(("A", "u", "POST /orders", "k"), fingerprint(self.body)):
            self.assertEqual(self.api.post("A", "u", "k", self.body, 0),
                             (409, "REQUEST_IN_PROGRESS"))
            self.assertEqual(self.api.post("A", "u", "k", self.changed, 0),
                             (409, "KEY_PAYLOAD_MISMATCH"))
        self.api.post("A", "u", "k", self.body, 1)
        self.assertEqual(self.api.post("A", "u", "k", self.changed, 2),
                         (409, "KEY_PAYLOAD_MISMATCH"))
        other_address = dict(self.body, shipping_address="Казань, ул. Садовая, д. 6")
        self.assertEqual(self.api.post("A", "u", "k", other_address, 3),
                         (409, "KEY_PAYLOAD_MISMATCH"))
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_checkout_survives_expiry(self):
        first = self.api.post("A", "u", "k", self.body, 0)
        self.assertEqual(self.api.post("A", "u", "k", self.body, DAY - 1), first)
        for key, now in (("other", DAY - 1), ("k", DAY), ("fresh", DAY + 1)):
            self.assertEqual(self.api.post("A", "u", key, self.body, now),
                             (409, "CHECKOUT_EXISTS", "/orders/42"))
        self.assertEqual(self.api.checkout("A", "u", "c42"), 42)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_tenants_and_customers(self):
        self.api.post("A", "u", "k", self.body, 0)
        self.assertEqual(self.api.get("B", "u", 42), (404, None))
        self.assertEqual(self.api.get("A", "v", 42), (404, None))
        self.assertEqual(self.api.post("B", "u", "k", self.changed, 1)[1], "/orders/42")
        self.assertEqual(self.api.post("A", "v", "k", self.body, 1)[1], "/orders/43")
        self.assertEqual(self.counts(), (3, 3, 3))


class SagaTests(unittest.TestCase):
    def setUp(self):
        self.s = Saga()

    def blocked(self, action):
        before = self.s.state, list(self.s.notifications)
        with self.assertRaises(ValueError):
            self.s.apply(action)
        self.assertEqual((self.s.state, self.s.notifications), before)

    def start(self):
        self.s.apply("reserve")
        self.assertEqual(self.s.state, RESERVED)
        self.s.send("authorize", self.s.amount)
        self.assertEqual(self.s.state, AUTH)

    def start_capture(self):
        self.start()
        self.s.apply("authorized", "bank1")
        self.assertEqual(self.s.state, HOLD)
        self.s.send("capture", self.s.amount)

    def test_confirm_after_both_facts(self):
        self.start_capture()
        self.blocked("commit")
        self.s.apply("captured", "bank2")
        self.assertEqual(self.s.state, PAID)
        self.assertEqual(self.s.notifications, [])
        self.blocked("release")
        self.s.apply("commit", "wh2")
        self.assertFalse(self.s.apply("commit", "wh2"))
        self.assertEqual(self.s.state, DONE)
        self.assertEqual(self.s.notifications, ["CONFIRMED"])

    def test_all_paths(self):
        # Перебираем каждый допустимый путь, в том числе таймауты нескольких фаз подряд.
        def walk(state, previous):
            self.assertNotIn(state, previous)
            if state.payment == "UNKNOWN":
                self.assertEqual(state.inventory, "RESERVED")
                self.assertIn(state.phase, ("authorize", "capture", "void"))
            if state.order in ("CANCELLED", "CONFIRMED"):
                self.assertNotIn(state, STEPS)
                self.assertIn(state, (NO_STOCK, CANCEL, CANCEL_AFTER_HOLD, DONE))
                return 1
            self.assertIn(state, STEPS)
            return sum(walk(child, previous + [state]) for child in STEPS[state].values())

        # Нет товара, отказ авторизации, успех, отказ списания с отменой блокировки.
        self.assertEqual(walk(NEW, []), 1 + 2 + 4 + 8)

    def test_no_stock_no_payment(self):
        self.s.apply("reject")
        self.blocked("authorize")
        self.assertEqual(self.s.state, NO_STOCK)
        self.assertEqual(self.s.sent, {})
        self.assertEqual(self.s.notifications, ["CANCELLED"])

    def test_decline_before_authorization(self):
        self.start()
        self.s.apply("declined")
        self.assertEqual(self.s.state, DECLINED)
        self.assertEqual(self.s.notifications, [])
        self.blocked("capture")
        self.s.apply("release", "wh2")
        self.assertFalse(self.s.apply("release", "wh2"))
        self.assertEqual(self.s.state, CANCEL)
        self.assertEqual(self.s.notifications, ["CANCELLED"])

    def test_refused_capture_requires_void_and_release(self):
        self.start_capture()
        self.blocked("declined")
        self.s.apply("capture_refused")
        self.assertEqual(self.s.state, VOID)
        self.blocked("release")
        self.s.apply("timeout")
        self.assertEqual(self.s.state, State("COMPENSATION_PENDING", "RESERVED", "UNKNOWN", "void"))
        self.blocked("release")
        self.s.apply("voided")
        self.assertEqual(self.s.state, VOIDED)
        self.assertEqual(self.s.notifications, [])
        self.s.apply("release")
        self.assertEqual(self.s.state, CANCEL_AFTER_HOLD)
        self.assertEqual(self.s.notifications, ["CANCELLED"])

    def test_unknown_authorization(self):
        self.start()
        self.s.apply("timeout")
        self.assertEqual(self.s.state, State("PAYMENT_PENDING", "RESERVED", "UNKNOWN", "authorize"))
        self.blocked("capture")
        self.blocked("release")
        self.assertFalse(self.s.send("authorize", self.s.amount))
        self.s.apply("authorized")
        self.assertEqual(self.s.state, HOLD)

    def test_repeated_commands_and_late_events(self):
        self.start_capture()
        self.s.apply("timeout")
        self.assertFalse(self.s.send("capture", self.s.amount))
        with self.assertRaises(ValueError):
            self.s.send("capture", self.s.amount + 1)
        self.assertEqual(list(self.s.sent), [("A", 42, "a8", "authorize"),
                                            ("A", 42, "a8", "capture")])
        self.s.apply("captured", "bank2")
        self.s.apply("commit", "wh2")
        self.assertFalse(self.s.apply("authorized", "bank1"))
        self.assertFalse(self.s.apply("captured", "bank2"))
        self.assertFalse(self.s.send("capture", self.s.amount))
        with self.assertRaises(ValueError):
            self.s.apply("declined", "bank2")
        for action in ("declined", "release", "timeout", "authorized", "capture_refused"):
            self.blocked(action)
        self.assertEqual(self.s.state, DONE)
        self.assertEqual(self.s.notifications, ["CONFIRMED"])

    def test_m11_same_order_number_in_two_stores(self):
        self.start()
        self.s.apply("declined", "result", ("A", 42, "a8"))
        self.assertEqual(outcome(self.s.state.payment, 85000, 400), "ON_TIME")
        self.assertEqual(self.s.state.order, "COMPENSATION_PENDING")
        self.s = Saga("B", 42, "b9")
        self.start_capture()
        self.s.apply("timeout")
        self.assertEqual(self.s.state, State("PAYMENT_PENDING", "RESERVED", "UNKNOWN", "capture"))
        self.blocked("release")
        self.blocked("commit")
        for identity in (("A", 42, "b9"), ("B", 41, "b9"), ("B", 42, "a8")):
            with self.assertRaises(ValueError):
                self.s.apply("captured", "result", identity)
        self.assertEqual(outcome(self.s.state.payment, 30000), "OPEN")
        self.s.apply("captured", "result", ("B", 42, "b9"))
        self.assertEqual(outcome(self.s.state.payment, 40000, 45000), "OPEN")
        self.assertEqual(outcome(self.s.state.payment, 45000, 45000), "LATE")
        self.assertEqual(self.s.state, PAID)

    def test_deadline_is_inclusive(self):
        for payment in ("CAPTURED", "DECLINED", "VOIDED"):
            self.assertEqual(outcome(payment, 29999, 100), "TOO_EARLY")
            self.assertEqual(outcome(payment, 30000, 30000), "ON_TIME")
            self.assertEqual(outcome(payment, 30001, 30001), "LATE")
        for pending in ("PENDING", "AUTHORIZED", "UNKNOWN"):
            self.assertEqual(outcome(pending, 30000), "OPEN")


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    if not result.wasSuccessful() or not result.testsRun:
        raise SystemExit(1)
    print(f"PASS Успешно выполнено {result.testsRun} проверок Orders.")
