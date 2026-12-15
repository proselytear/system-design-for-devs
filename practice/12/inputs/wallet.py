"""Два порядка фиксации резервов и два правила обработки отказа."""
import csv
from pathlib import Path

START = 10_000


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def read_rows():
    with Path(__file__).with_suffix(".csv").open(encoding="utf-8-sig", newline="") as src:
        items = list(csv.DictReader(src))
    rows = {r["delivery_id"]: r for r in items}
    check(len(items) == 3 and set(rows) == {"d1", "d2", "d3"}, "Нужны три доставки d1, d2, d3")
    for r in items:
        check((r["wallet_id"], r["currency"], r["operation"]) == ("w7", "RUB", "reserve"),
              "В опыте один кошелёк w7 и резервы в RUB")
        check(int(r["amount_minor"]) > 0, "Сумма резерва должна быть положительной")
        check(r["idempotency_key"] and r["purchase_id"], "Пропущен ключ или номер покупки")
    first, second, retry = (rows[k] for k in ("d1", "d2", "d3"))
    check(int(first["received_ms"]) == int(second["received_ms"]) < int(retry["received_ms"]),
          "Две одновременные команды должны прийти раньше повтора")
    for key in ("purchase_id", "idempotency_key"):
        check(first[key] != second[key] and first[key] == retry[key], "Проверьте поле " + key)
    check(int(first["amount_minor"]) == int(retry["amount_minor"]), "У повтора изменилась сумма")
    return rows


def reconcile(free, held, active, credited=0):
    check(min(free, held) >= 0 and free + held == START + credited, "Нарушен баланс кошелька")
    check(held == sum(active.values()), "Сумма активных резервов расходится с held")


def replay(rows, order, remember, cancel=False, topup=False):
    first, second = order
    rule = "Сохраняем отказ" if remember else "После отказа ключ свободен"
    check(not (cancel and topup), "Отмена и пополнение относятся к разным опытам")
    event = "отмена p22" if cancel else "пополнение" if topup else "без дополнительных действий"
    print(f"\n{first}, {second}, d3. {rule}. До d3 {event}.")
    credited = 0
    free, held = START, 0
    active, decisions = {}, {}

    def record(step, outcome, reply):
        reconcile(free, held, active, credited)
        reserves = ", ".join(f"{p} на {v}" for p, v in active.items()) or "нет"
        print(f"{step} | доступно {free} | held {held} | резервы {reserves} | {outcome} | клиенту {reply}")

    for name in (first, second, "d3"):
        if name == "d3" and cancel:
            purchase = rows["d2"]["purchase_id"]
            check(purchase in active and rows["d1"]["purchase_id"] not in active,
                  "Для опыта с отменой нужен резерв по d2 и отказ по d1")
            amount = active.pop(purchase)
            free += amount
            held -= amount
            record("Отмена " + purchase, "резерв освобождён", "отмена подтверждена")

        if name == "d3" and topup:
            # Пополнение уже проведено отдельно. Внешнего вызова здесь нет.
            credited = 4000
            free += credited
            record("Пополнение", "зачислено 4000", "пополнение подтверждено")
        row = rows[name]
        key, purchase = row["idempotency_key"], row["purchase_id"]
        amount = int(row["amount_minor"])
        before = (free, held, active.copy())
        if key in decisions:
            old_purchase, old_amount, result = decisions[key]
            check((purchase, amount) == (old_purchase, old_amount), "Конфликт данных под одним ключом")
            action = "ответ из журнала"
        else:
            action = "проверка остатка"
            if free >= amount:
                check(purchase not in active, "У покупки уже есть резерв")
                free -= amount
                held += amount
                active[purchase] = amount
                result = "резерв создан"
            else:
                result = "отказ"
            if remember or result != "отказ":
                decisions[key] = (purchase, amount, result)
        if name == "d3" and not cancel and not topup:
            check(before == (free, held, active), "Повтор изменил кошелёк")
        label = f"{name} в {row['received_ms']} мс, {purchase}, {key}"
        record(label, f"{action}, {result}", "ответ потерян" if name == "d1" else result)


def main():
    rows = read_rows()
    print("Кошелёк w7. Суммы в копейках. Сам резерв не создаёт проводок между счетами.")
    for order in (("d1", "d2"), ("d2", "d1")):
        for remember in (True, False):
            replay(rows, order, remember)
    for remember in (True, False):
        replay(rows, ("d2", "d1"), remember, cancel=True)
    for remember in (True, False):
        replay(rows, ("d2", "d1"), remember, topup=True)
    print("\nОтдельный расчёт. Половина из 1 000 переводов в секунду затрагивает одну строку.")
    for ms in (1, 3):
        print(f"При {ms} мс на операцию нужно {500 * ms} мс блокировки за секунду. Доступно 1 000 мс.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as error:
        raise SystemExit(f"Проверьте wallet.csv и ход опыта. {error}") from None
