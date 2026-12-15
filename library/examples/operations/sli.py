"""Преобразование учебной выборки в счётчики Orders без доступа к сети."""
from collections import Counter
from dataclasses import dataclass

# Ключу соответствует один запрос шлюза, одна попытка оплаты или один итог заказа.
# Повтор POST получает другой идентификатор запроса. Для опросов банка ключ прежний.
OBJECTIVES = ("post", "post_fast", "get_fast", "get_p99", "payment", "notification")
TERMINAL = {"CAPTURED", "DECLINED", "VOIDED"}


@dataclass(frozen=True)
class Event:
    operation: str
    key: str
    start_ms: int
    outcome: str
    elapsed_ms: int = 0
    eligible: bool = True
    tenant: str = "A"


def classification(event, cutoff_ms):
    """На входе уже объединённые факты, один на каждую единицу учёта."""
    op, status, ms = event.operation, event.outcome, event.elapsed_ms
    if event.tenant not in ("A", "B") or ms < 0:
        raise ValueError(event)
    if not event.eligible:
        return {}
    if op in ("post", "get"):
        if event.start_ms + ms > cutoff_ms:
            raise ValueError("Для HTTP нужны завершённые наблюдения, включая таймауты")
        if op == "post":
            return {"post": status == "201", "post_fast": status == "201" and ms <= 800}
        result = {"get_fast": status == "200" and ms <= 150}
        if status == "200":
            result["get_p99"] = ms <= 150
        return result
    deadlines = {"payment": 30000, "notification": 60000}
    limit = deadlines[op]
    if event.start_ms + limit > cutoff_ms:
        return {}
    known = status in TERMINAL if op == "payment" else status == "ACCEPTED"
    return {op: known and ms <= limit}


def count(events, start_ms, end_ms, cutoff_ms):
    if not start_ms < end_ms <= cutoff_ms:
        raise ValueError("Недопустимые границы")
    result, seen = Counter(), {}
    for item in events:
        if not start_ms <= item.start_ms < end_ms:
            continue
        key = item.tenant, item.operation, item.key
        if key in seen:
            if seen[key] != item:
                raise ValueError("Противоречащие факты для одного ключа")
            continue
        seen[key] = item
        for objective, success in classification(item, cutoff_ms).items():
            result[item.tenant, objective, "good" if success else "bad"] += 1
    return result


def fixture():
    # HTTP на шлюзе, отдельно 409 при конкуренции и явный конфликт тела.
    rows = [Event("post", str(i), 0, status, ms) for i, (status, ms) in enumerate((
        ("201", 800), ("201", 801), ("429", 5), ("409", 5), ("503", 1), ("TIMEOUT", 900)))]
    rows += [Event("post", "wrong-body", 0, "409", 1, eligible=False),
             Event("get", "1", 0, "200", 150), Event("get", "2", 0, "200", 151),
             Event("get", "3", 0, "500", 9), Event("get", "4", 0, "404", 1, eligible=False)]
    for i, (status, ms) in enumerate((("CAPTURED", 30000), ("DECLINED", 400),
                                      ("VOIDED", 29999), ("CAPTURED", 30001),
                                      ("AUTHORIZED", 100), ("UNKNOWN", 0))):
        rows.append(Event("payment", str(i), 0, status, ms, tenant="B"))
    # Ровно в момент среза срок истёк у mature. Для early срок ещё не истёк.
    rows += [Event("payment", "mature", 30000, "PENDING", tenant="B"),
             Event("payment", "early", 30001, "CAPTURED", 10, tenant="B"),
             Event("notification", "n1", 0, "ACCEPTED", 60000),
             Event("notification", "n1", 0, "ACCEPTED", 60000),
             Event("notification", "n2", 0, "NOT_STARTED"),
             Event("notification", "n3", 1, "NOT_STARTED"),
             Event("post", "outside", 31000, "201", 100)]
    counts = count(rows, start_ms=0, end_ms=31000, cutoff_ms=60000)
    expected = {("A", "post"): (2, 4), ("A", "post_fast"): (1, 5),
                ("A", "get_fast"): (1, 2), ("A", "get_p99"): (1, 1),
                ("B", "payment"): (3, 4), ("A", "notification"): (1, 1)}
    if sum(counts.values()) != sum(sum(pair) for pair in expected.values()):
        raise AssertionError(counts)
    for (tenant, objective), pair in expected.items():
        if tuple(counts[tenant, objective, status] for status in ("good", "bad")) != pair:
            raise AssertionError((tenant, objective, counts))
    return counts


if __name__ == "__main__":
    data = fixture()
    print("# HELP orders_sli_events_total Eligible observations grouped by objective and result.")
    print("# TYPE orders_sli_events_total counter")
    for tenant in ("A", "B"):
        for objective in OBJECTIVES:
            for status in ("good", "bad"):
                tags = f'tenant="{tenant}",objective="{objective}",result="{status}"'
                print(f"orders_sli_events_total{{{tags}}} {data[tenant, objective, status]}")
