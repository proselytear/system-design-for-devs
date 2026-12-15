"""Пересчитать Orders и сверить таблицы расчётов и требования паспорта."""
import argparse
import json
from fractions import Fraction
from math import ceil, floor
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs" / "requirements"
HOUR = 3600
DAY = 24 * HOUR


def display(value, places=0):
    """Округляем только столбец ответа. При равенстве выбираем чётное."""
    scale = 10 ** places
    scaled = abs(value * scale)
    if places == 0 and scaled != int(scaled):
        raise ValueError(f"Вместо целого количества получено {value}")
    whole, part = divmod(round(scaled), scale)
    sign = "−" if value < 0 else ""
    tail = f",{part:0{places}d}" if places else ""
    return sign + f"{whole:,}".replace(",", " ") + tail


def calculate(data):
    rows = {}

    def row(label, *values):
        if label in rows:
            raise ValueError(f"Повтор строки {label}")
        rows[label] = tuple(x if isinstance(x, str) else display(x) for x in values)

    b, g = data["baseline"], data["growth"]
    daily = b["daily_active_users"] * b["orders_per_user_day"]
    avg = daily / DAY
    duration = b["busy_hours"] * HOUR
    busy = daily * b["busy_fraction"]
    rate = busy / duration
    utilization = g["max_utilization"]
    if not (0 < duration < DAY and 0 < busy <= daily and 0 < utilization <= 1):
        raise ValueError("Проверьте длительность окна, долю заказов и загрузку")
    if b["daily_active_users"] > b["registered_users"]:
        raise ValueError("Число активных покупателей превышает число зарегистрированных")
    row("Покупатели", b["registered_users"], b["daily_active_users"])
    row("Оформления за сутки", daily)
    row("Загруженное окно", busy, duration, display(rate, 2))
    row("Остаток суток", daily - busy, DAY - duration, display((daily-busy)/(DAY-duration), 2))
    row("Входящие тела POST", display(rate * b["request_bytes"] * 8 / 10**6, 3))
    row("Исходящие тела ответов", display(rate * b["response_bytes"] * 8 / 10**6, 3))
    row("Исходное время POST", b["mean_ms"], b["p95_ms"])
    # В основном POST ожидания банка нет. У S3 две последовательные части.
    fixed = g["s3_fixed_ms"]
    s3 = fixed + g["s3_provider_ms"]
    s3_slow = fixed + g["s3_slow_provider_ms"]
    row("S3, обычный ответ", fixed, g["s3_provider_ms"], s3)
    row("S3, медленный ответ", fixed, g["s3_slow_provider_ms"], s3_slow)
    for k in [1, *g["daily_factors"]]:
        r = rate * k
        row(f"Рост ×{k}", daily*k, display(avg*k, 2), display(r, 2),
            display(r*b["mean_ms"]/1000, 2), display(r*s3/1000, 2), display(r*s3_slow/1000, 2),
            display(r/utilization, 2))

    sale = data["sale"]
    peak = avg * sale["daily_mean_factor"]
    seconds = sale["hours"] * HOUR
    count = peak * seconds
    if not (0 < seconds < DAY and 0 < count <= daily and sale["initial_queue"] >= 0):
        raise ValueError("Распродажа не укладывается в сутки или очередь отрицательна")
    tail = (daily - count) / (DAY - seconds)
    service = sale["service_posts_per_second"]
    backlog = max(0, sale["initial_queue"] + count - service*seconds)
    if service <= tail:
        raise ValueError("После распродажи нет свободной мощности для разбора очереди")
    drain = backlog / (service - tail)
    if drain > DAY - seconds:
        raise ValueError("К концу суток очередь ещё не разобрана")
    reads = sale["reads_per_write"]
    row("Час распродажи", count, display(peak, 2), count*reads, display(peak*reads, 2))
    row("После распродажи", daily-count, display(tail, 4), (daily-count)*reads, display(tail*reads, 2))
    row("За весь день", daily, display(avg, 2), daily*reads, display(avg*reads, 2))
    row("Обработано за час", sale["initial_queue"] + count - backlog)
    row("Очередь к концу часа", backlog)
    row("Скорость сокращения очереди", display(service-tail, 4))
    row("Время разбора очереди", display(drain, 2))
    test = data["load_test"]
    step = test["posts_per_second"]
    row("Отправлено за ступень", step*test["minutes"]*60)
    row("Превышение над распродажей", display(100*(step/peak-1), 2))
    row("Мощность для распродажи", display(peak/utilization, 2))
    row("Мощность для ступени", display(step/utilization, 2))

    storage = data["storage"]
    size = storage["order_bytes"] + storage["items_per_order"]*storage["item_bytes"]
    full_days = storage["retention_years"]*storage["days_per_year"]
    hot = storage["hot_days"]
    row("Байт на заказ", size)
    for name, days in [("Сутки", 1), ("Горячие данные", hot), ("Год", storage["days_per_year"]),
                       ("Весь срок", full_days), ("За пределами горячего периода", full_days-hot)]:
        row(name, days, daily*days, display(daily*days*size/10**9, 2))
    migration = data["migration"]
    row("Пакеты миграции", ceil(migration["rows_at_start"]/migration["rows_per_batch"]))

    slo, example = data["slo"], data["outage_example"]
    days = slo["window_days"]
    posts = daily*days
    gets = example["get_requests_in_window"]
    post_budget = floor(posts*(1-slo["post_success"]))
    get_budget = floor(gets*(1-slo["get_fast_success"]))
    row("Успешные POST", display(100*slo["post_success"], 2), posts, post_budget)
    row("Быстрые успешные POST", slo["post_fast_limit_ms"], display(100*slo["post_fast_success"], 1),
        posts, floor(posts*(1-slo["post_fast_success"])))
    row("Быстрые успешные GET", slo["get_fast_limit_ms"], display(100*slo["get_fast_success"], 1),
        gets, get_budget)
    row("p99 успешных GET", slo["get_success_p99_limit_ms"])
    row("Известен итог оплаты", slo["payment_limit_seconds"],
        display(100*slo["payment_outcome_within_limit"], 1))
    row("Шлюз принял уведомление", slo["notification_limit_seconds"],
        display(100*slo["notification_accepted_within_limit"]))
    outage = example["outage_minutes"]
    for r in example["get_rates_per_second"]:
        lost = r*outage*60
        row(f"Поток {r} GET/с", lost, display(100*lost/get_budget, 2), get_budget-lost)
    minutes = days*24*60*(1-example["time_availability"])
    row("Бюджет по времени", display(minutes, 2))
    row("Расход по времени", display(100*outage/minutes, 2))

    a = data["availability"]
    api = 1 - (1-a["each_api"])**a["api_instances"]
    ceiling = a["gateway"]*a["database"]
    path = ceiling*api
    expected_failures = posts*(1-path)
    row("Пул API", display(100*api, 4))
    row("Путь оформления", display(100*path, 12))
    row("Предел при идеальном API", display(100*ceiling, 6))
    row("Ожидаемое число неуспешных POST", display(expected_failures, 2))
    row("Расход бюджета POST", display(expected_failures*100/post_budget, 2))
    row("Независимые сервисы", display(100*a["each_service"]**a["required_services"], 2))
    row("Совпадающий простой", display(100*a["each_service"], 1))
    return rows


def check(rows, text):
    pending = rows.copy()
    errors = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = tuple(x.strip() for x in line.strip("|").split("|"))
        label = cells[0]
        if label in rows:
            if label not in pending:
                errors.append(f"Повтор строки {label}")
                continue
            expected = pending.pop(label)
            if cells[-len(expected):] != expected:
                errors.append(f"{label}. По расчёту {' / '.join(expected)}")
    errors.extend(f"Нет строки {name}" for name in pending)
    if errors:
        raise SystemExit("\n".join(errors))
    count = sum(map(len, rows.values()))
    print(f"PASS Сверка calculations.md прошла. Проверено ячеек {count}, строк {len(rows)}.")


def check_passport(data, text):
    """Сверяем значения в единицах паспорта, включая границы срока ключа и целей."""
    slo, recovery = data["slo"], data["recovery"]
    lines = {}
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [x.strip() for x in line.strip("|").split("|")]
            lines[cells[0]] = cells[1:]
    limits = [
        ("Окно оценки", text, f"**{slo['window_days']} суток**"),
        ("Срок ключа", text, f"меньше {data['idempotency_key_ttl_seconds']/HOUR} часов"),
    ]
    for label, key in [
        ("Приём заказа", "post_success"),
        ("Быстрый приём", "post_fast_success"),
        ("Просмотр", "get_fast_success"),
        ("Оплата", "payment_outcome_within_limit"),
        ("Уведомление", "notification_accepted_within_limit"),
    ]:
        cell = lines[label][-1]
        if not (cell.startswith("≥ ") and cell.endswith("%")):
            raise SystemExit(f"Нет порога в процентах для строки {label}")
        limits.append((label, Fraction(cell[2:-1].replace(",", "."))/100, slo[key]))
    for label, key, unit in [
        ("Быстрый приём", "post_fast_limit_ms", "мс"),
        ("Просмотр", "get_fast_limit_ms", "мс"),
        ("Оплата", "payment_limit_seconds", "с"),
        ("Уведомление", "notification_limit_seconds", "с"),
    ]:
        limits.append((label, lines[label][0], f" {slo[key]} {unit} "))
    limits.extend([
        ("p99", lines["Задержка просмотра"][-1], f"≤ {slo['get_success_p99_limit_ms']} мс"),
        ("RTO заказов", lines["Заказы и платежи"][0], f"{recovery['orders_payments_rto_minutes']} минут"),
        ("RPO заказов", lines["Заказы и платежи"][1], f"{recovery['orders_payments_rpo_minutes']} минута"),
        ("RTO уведомлений", lines["Уведомления"][0], f"{recovery['notifications_rto_minutes']/60} часа"),
        ("RTO отчётов", lines["Отчёты"][0], f"{recovery['reports_rto_minutes']/60} часа"),
    ])
    for name, source, expected in limits:
        partial = isinstance(expected, str) and (source is text or expected.startswith(" "))
        if not (expected in source if partial else expected == source):
            raise SystemExit(f"Расхождение в паспорте. {name}, ожидается {str(expected).strip()}")
    print(f"PASS Параметры паспорта совпали с inputs.json. Проверок {len(limits)}.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--inputs", type=Path, default=DOCS / "inputs.json", help="Файл параметров")
    cli.add_argument("--show", action="store_true", help="Вывести таблицу без сверки с образцом")
    args = cli.parse_args()
    data = json.loads(args.inputs.read_text(encoding="utf-8"), parse_float=Fraction, parse_int=Fraction)
    results = calculate(data)
    if args.show:
        for label, numbers in results.items():
            print(" | ".join([label, *numbers]))
    else:
        g = data["growth"]
        if g["s3_fixed_ms"] + g["s3_slow_provider_ms"] != g["degraded_mean_ms"]:
            raise SystemExit("Время медленного S3 не совпало с контрольным degraded_mean_ms")
        check(results, (DOCS / "calculations.md").read_text(encoding="utf-8"))
        check_passport(data, (DOCS / "passport.md").read_text(encoding="utf-8"))
