"""Реализуйте этот адаптер для учебной БД или своего приложения."""
from contextlib import contextmanager
from lab import Lab, CATALOG, MEMBERS


class Orders(Lab):
    @contextmanager
    def transaction(self, who, shop):
        """Установите проверенный контекст на время транзакции. Очистите при любом исходе."""
        raise NotImplementedError("Привяжите контекст к транзакции")
        yield

    def read_active(self, order_id):
        """Верните (tenant, id, total) из БД либо None. Вне транзакции данных нет."""
        raise NotImplementedError("Учитывайте роль и владельца записи")

    def get(self, who, shop, order_id):
        """Верните (код HTTP, результат read_active либо None). Включите кэш."""
        raise NotImplementedError("Считайте реальные чтения БД в self.reads")

    def post(self, who, shop, key, body, now):
        """Верните (код HTTP, Location либо None). now задан в секундах."""
        raise NotImplementedError("Сохраните заказ, результат и Outbox за одну транзакцию")

    def consume(self, shop, event_id, order_id):
        """Источник Orders уже проверен. Получатель Inventory учитывает резерв в effects."""
        raise NotImplementedError("Определите, когда событие уже было обработано")
