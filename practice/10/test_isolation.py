"""Пять независимых проверок. Запуск из этого каталога через python3 -m unittest -v."""
import unittest
from lab import SA, SB, CA, CB, OTHER, BODY, KEY
from orders import Orders


class Isolation(unittest.TestCase):
    def setUp(self):
        self.s = Orders()
        self.addCleanup(self.s.close)

    def test_access(self):
        before = {shop: self.s.snapshot(shop) for shop in "AB"}
        for actor, shop, total in ((SA, "A", 15500), (SB, "B", 4900),
                                   (CA, "A", 15500), (CB, "B", 4900)):
            self.assertEqual(self.s.get(actor, shop, 42), (200, (shop, 42, total)))
        self.s.cache.clear()
        for actor, shop, expected in ((OTHER, "A", (404,)), (None, "A", (401,)),
                                      (SA, "B", (403, 404)), (SB, "A", (403, 404))):
            status, data = self.s.get(actor, shop, 42)
            self.assertIn(status, expected)
            self.assertIsNone(data)
        self.assertEqual(before, {shop: self.s.snapshot(shop) for shop in "AB"})

    def test_cache(self):
        before = {shop: self.s.snapshot(shop) for shop in "AB"}
        a, b = (SA, "A", 15500), (SB, "B", 4900)
        for first, second in ((a, b), (b, a)):
            self.s.cache.clear()
            start = self.s.reads
            requests = (first, first, second, first)
            for (actor, shop, total), expected in zip(requests, (1, 1, 2, 2)):
                self.assertEqual(self.s.get(actor, shop, 42), (200, (shop, 42, total)))
                self.assertEqual(self.s.reads - start, expected,
                                 f"Проверьте число чтений из БД после запроса {shop}/42")
            status, data = self.s.get(OTHER, "A", 42)
            self.assertEqual(status, 404)
            self.assertIsNone(data)
        self.assertEqual(before, {shop: self.s.snapshot(shop) for shop in "AB"})

    def test_checkout(self):
        results = {}
        for actor, shop, neighbor, total in ((CA, "A", "B", 15500), (CB, "B", "A", 4900)):
            other = self.s.snapshot(neighbor)
            results[shop] = self.s.post(actor, shop, KEY, BODY, 0)
            rows = self.s.snapshot(shop)
            self.assertEqual(len(rows["orders"]), 2)
            tenant, oid, owner, checkout, amount, state = rows["orders"][-1]
            self.assertEqual((tenant, owner, checkout, amount, state),
                             (shop, "c7", BODY[0], total, "PENDING"))
            self.assertEqual(results[shop], (201, f"/orders/{oid}"))
            self.assertEqual(rows["outbox"], [(shop, oid, "OrderCreated")])
            self.assertEqual(len(rows["requests"]), 1)
            self.assertEqual(self.s.snapshot(neighbor), other)
        stable = {shop: self.s.snapshot(shop) for shop in "AB"}
        for actor, shop in ((CA, "A"), (CB, "B")):
            self.assertEqual(self.s.post(actor, shop, KEY, BODY, 60), results[shop])
        changed = (BODY[0], BODY[1], 2, BODY[3])
        self.assertEqual(self.s.post(CA, "A", KEY, changed, 61), (409, None))
        self.assertEqual(self.s.post(CB, "B", KEY, BODY, 62), results["B"])
        self.assertEqual(stable, {shop: self.s.snapshot(shop) for shop in "AB"})

    def test_delivery(self):
        for shop, neighbor in (("A", "B"), ("B", "A")):
            other = self.s.snapshot(neighbor)
            self.s.consume(shop, "e5", 42)
            after = self.s.snapshot(shop)
            self.assertEqual(after["effects"], [(shop, 42)])
            self.assertEqual(after["inbox"], [(shop, "Orders", "Inventory", "e5")])
            self.s.consume(shop, "e5", 42)
            self.assertEqual(self.s.snapshot(shop), after)
            self.assertEqual(self.s.snapshot(neighbor), other)

    def test_pool(self):
        before = {shop: self.s.snapshot(shop) for shop in "AB"}
        identity = self.s.connection_id()
        db = self.s.db
        # Контрольная запись существует только на этом соединении и не затрагивает заказы.
        db.execute("CREATE TEMP TABLE pool_probe(note TEXT PRIMARY KEY)")
        def verify_return():
            self.assertIs(self.s.db, db)
            self.assertEqual(self.s.connection_id(), identity)
            self.assertFalse(db.in_transaction, "Транзакция осталась открыта")
            self.assertIsNone(self.s.active)
            self.assertIsNone(self.s.read_active(42))

        for rollback in (False, True):
            try:
                with self.s.transaction(SA, "A"):
                    self.assertIs(self.s.db, db)
                    self.assertEqual(self.s.connection_id(), identity)
                    self.assertTrue(db.in_transaction, "Для A нет активной транзакции")
                    self.assertEqual(self.s.read_active(42), ("A", 42, 15500))
                    self.assertTrue(db.in_transaction, "Транзакция A завершилась во время чтения")
                    db.execute("INSERT INTO pool_probe VALUES(?)", ("rollback" if rollback else "commit",))
                    if rollback:
                        raise InterruptedError("Учебный откат")
            except InterruptedError:
                self.assertTrue(rollback)
            verify_return()
            self.assertEqual(db.execute("SELECT note FROM pool_probe ORDER BY note").fetchall(),
                             [("commit",)], "Проверьте фиксацию при успехе и откат при исключении")
            with self.s.transaction(SB, "B"):
                self.assertIs(self.s.db, db)
                self.assertEqual(self.s.connection_id(), identity)
                self.assertTrue(db.in_transaction, "Для B нет активной транзакции")
                self.assertEqual(self.s.read_active(42), ("B", 42, 4900))
                self.assertTrue(db.in_transaction, "Транзакция B завершилась во время чтения")
            verify_return()
        self.assertEqual(before, {shop: self.s.snapshot(shop) for shop in "AB"})


if __name__ == "__main__":
    unittest.main()
