"""Локальная сверка. Читает данные рядом с программой и не изменяет их."""
import argparse
import csv
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parent


HINTS = {
    "orders_per_day": "У каждого прогноза своя кратность относительно исходных суток. Проверьте период расчёта.",
    "daily_rps": "Переведите объём одного дня выбранного профиля в запросы за секунду.",
    "peak_rps": "Пересчитайте долю заказов в загруженные часы и длительность этих часов в секундах.",
    "mean_at_120": "Возьмите пиковую частоту этого профиля и среднее время 120 мс в секундах.",
    "mean_at_440": "Возьмите пиковую частоту этого профиля и среднее время 440 мс в секундах.",
    "capacity_rps_integer": "При выбранной мощности пиковая нагрузка должна укладываться в лимит загрузки. Уменьшите мощность на единицу и проверьте снова.",
    "max_active": "Проследите занятые места сразу после допусков. Освобождения на той же отметке обработайте первыми.",
    "p95_ms": "Возьмите только ответы 201. Время в миллисекундах включает собственную работу и ожидание банка.",
    "p99_ms": "Сравните задержки всех ответов 201 в этом прогоне. Проверьте единицу времени и обе части задержки.",
    "final_201": "Проверьте, какие запросы из столбца active завершатся после снимка.",
    "final_429": "Сверьте сумму обоих кодов после завершения всех запросов с числом поступлений.",
    "fast_pct": "Знаменатель включает все поступления, в том числе отказы. Укажите процент быстрых 201.",
    "minimum_slots": "Снимите ограничение мест и проследите, сколько запросов успеют занять места до первого освобождения.",
    "unfinished": "Сравните скорости поступления и завершения заданий за весь интервал. Включите задания в работе.",
    "drain_seconds": "Когда вход остановлен, с какой скоростью завершаются оставшиеся задания? Укажите длительность в секундах."
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, f"Ключ {key!r} встречается дважды. Оставьте одно значение.")
        result[key] = value
    return result


def invalid_number(value):
    raise ValueError(f"{value} недопустимо в JSON. Введите конечное число.")


def read(name):
    try:
        with (ROOT / name).open(encoding="utf-8-sig", newline="") as src:
            if name.endswith(".json"):
                data = json.load(src, object_pairs_hook=unique_pairs, parse_constant=invalid_number)
                require(isinstance(data, dict), "Внешний уровень должен быть объектом JSON в фигурных скобках.")
                return data
            rows = csv.DictReader(src, strict=True)
            fields = rows.fieldnames
            require(fields and all(fields) and len(fields) == len(set(fields)), "Проверьте заголовки столбцов CSV.")
            data = list(rows)
            require(data and all(None not in row and None not in row.values() for row in data),
                    "Проверьте число столбцов и наличие строк в CSV.")
            return data
    except FileNotFoundError:
        raise SystemExit(f"Нет файла {name} рядом с check.py. Восстановите его из копии этого практикума.") from None
    except UnicodeError:
        raise SystemExit(f"Сохраните {name} в кодировке UTF-8.") from None
    except json.JSONDecodeError as err:
        raise SystemExit(f"Ошибка JSON в {name}, строка {err.lineno}, столбец {err.colno}. "
                         "Проверьте скобки, запятые, двойные кавычки и десятичную точку.") from None
    except (OSError, ValueError, csv.Error, RecursionError) as err:
        raise SystemExit(f"Проверьте {name}. {err}") from None


def hint(name):
    return HINTS.get(name) or HINTS.get(name.rsplit(".", 1)[-1], "")


def agrees(value, target):
    if type(target) is int:
        return value == target
    try:
        return abs(value - target) <= 0.000051
    except OverflowError:
        return False


def verify(work, expected, prefix=""):
    errors = []
    for key, target in expected.items():
        name = prefix + key
        value = work.get(key)
        if key not in work:
            errors.append(name + " отсутствует в work.json. Сверьте имя и вложенность с исходным шаблоном.")
        elif isinstance(target, dict):
            if isinstance(value, dict):
                errors.extend(verify(value, target, name + "."))
            else:
                errors.append(name + " должно быть группой полей в фигурных скобках. Проверьте вложенность в шаблоне.")
        elif value is None:
            errors.append(name + " пока не заполнено")
        elif target is str:
            if not isinstance(value, str) or not value.strip():
                errors.append(name + " требует пояснения. Введите текст в двойных кавычках.")
        elif type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
            errors.append(name + " должно быть конечным числом без кавычек. Для дробной части используйте точку.")
        elif not agrees(value, target):
            errors.append(name + " требует пересчёта")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", action="store_true", help="сверить заполненный work.json")
    args = parser.parse_args()
    expected = model()
    work = read("work.json")
    print("Входные данные прочитаны.", flush=True)
    if not args.work:
        print("Для самопроверки заполните work.json и запустите python3 check.py --work")
        return
    errors = verify(work, expected)
    if errors:
        messages = []
        first_blank = True
        for error in errors:
            messages.append(error)
            blank = error.endswith("пока не заполнено")
            tip = hint(error.split()[0])
            if tip and (not blank or first_blank):
                messages.append("  " + tip)
            if blank:
                first_blank = False
        messages.append("Сохраните правки в work.json и повторите python3 check.py --work. В self-check.md есть ручная проверка.")
        raise SystemExit("\n".join(messages))
    print("Числа согласованы, поля заполнены. Проверьте ход решения и схемы по self-check.md.")


def replay(load, ms, row):
    import heapq
    # Единица модельного времени равна 1 / (1000 × частота) секунды.
    rate = load["posts_per_second"]
    total = load["minutes"] * 60 * rate
    active = []
    rejected = high = 0
    for i in range(total):
        t = i * 1000
        while active and active[0] <= t:
            heapq.heappop(active)
        if len(active) >= load["capacity"]:
            rejected += 1
        else:
            heapq.heappush(active, t + ms * rate)
            high = max(high, len(active))
    left = sum(t > total * 1000 for t in active)
    done = total - rejected
    require(left == int(row["active"]) and done - left == int(row["finished_201"]),
            "Снимок расходится с условиями S3")
    return dict(max_active=high, p95_ms=ms, p99_ms=ms, final_201=done, final_429=rejected,
                fast_pct=(done if ms <= load["fast_ms"] else 0) * 100 / total,
                minimum_slots=math.ceil(ms * rate / 1000))


def model():
    d = read("inputs.json")
    g, bg = d["growth"], d["background"]
    require(len(g["daily_factors"]) == 2, "Проверьте множители S1 и S2 в inputs.json.")
    profiles = {}
    for key, k in zip(("base", "S1", "S2"), (1, *g["daily_factors"])):
        n = d["orders_per_day"] * k
        peak = n * d["busy_fraction"] / (d["busy_hours"] * 3600)
        profiles[key] = dict(orders_per_day=n, daily_rps=n / 86400, peak_rps=peak,
                             mean_at_120=peak * d["base_mean_ms"] / 1000,
                             mean_at_440=peak * g["degraded_mean_ms"] / 1000,
                             capacity_rps_integer=math.ceil(peak / g["max_utilization"]))
    rows = read("snapshots.csv")
    require(len(rows) == 2, "В snapshots.csv ожидается по одной строке для normal и slow.")
    times = {r["run"]: int(r["provider_ms"]) for r in rows}
    require(times == {"normal": g["s3_provider_ms"], "slow": g["s3_slow_provider_ms"]},
            "Сверьте время ожидания банка в snapshots.csv и inputs.json для обоих прогонов.")
    runs = {r["run"]: replay(d["load_test"], g["s3_fixed_ms"] + int(r["provider_ms"]), r)
            for r in rows}
    require(set(runs) == {"normal", "slow"}, "Ожидаются оба прогона")
    debt = max(0, bg["jobs_per_second"] - bg["completed_per_second"]) * bg["seconds"]
    return dict(profiles=profiles, runs=runs,
                background=dict(unfinished=debt, drain_seconds=debt / bg["completed_per_second"]))


if __name__ == "__main__":
    try:
        main()
    except KeyError as error:
        raise SystemExit(f"В исходных данных нет поля или строки {error}. Сравните имена с исходной копией.") from None
    except (TypeError, ValueError, ArithmeticError, AttributeError, IndexError) as error:
        raise SystemExit(f"Проверьте исходные данные и единицы измерения. {error}") from None
