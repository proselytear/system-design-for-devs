"""Локальная сверка. Читает данные рядом с программой и не изменяет их."""
import argparse
import csv
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parent


HINTS = {
    "total_kopecks": "В lines умножьте цену каждой позиции в копейках на количество. Проверьте, все ли позиции вошли в сумму.",
    "orders_per_day": "Для суточного объёма возьмите число активных покупателей за день. Сравните его с числом зарегистрированных.",
    "daily_rps": "Разделите суточный объём на число секунд в сутках.",
    "peak_rps": "Выделите долю заказов в загруженные часы. Длительность этого интервала переведите в секунды.",
    "peak_in_mbps": "Проверьте размер запроса, частоту на пике и перевод байтов в биты. В Мбит миллион бит.",
    "peak_out_mbps": "Сопоставьте объём ответа в байтах с исходящим трафиком. Переведите биты за секунду в десятичные Мбит/с.",
    "peak_mean_in_flight": "Используйте среднее время POST в секундах. Сравните выбранное время с mean_ms.",
    "acceptance_budget": "Сколько запросов за всё окно могут остаться без 201? Возьмите цель post_success и округлите бюджет вниз.",
    "speed_budget": "Примените долю допустимых нарушений post_fast_success ко всем запросам за окно. Округлите бюджет вниз.",
    "downtime_seconds": "Возьмите окно в секундах и выделите долю недоступности по времени из time_availability.",
    "two_attempts.orders": "Сравните продавца, покупателя и checkout_id у first и retry.",
    "two_attempts.jobs": "Какая ветка создаёт исходное задание, а какая читает сохранённый ответ?",
    "two_attempts.fast_events": "Проверьте код и длительность на шлюзе для first и retry. Что увидит шлюз при потере ответа клиентом?",
    "changed_address": "Укажите код ответа и объясните роль нового адреса при прежнем ключе.",
    "at_expiry": "Объясните код ответа на границе срока ключа. Что известно о прежнем checkout_id?"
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--work", action="store_true", help="сверить заполненный work.json")
    mode.add_argument("--snapshot", choices=("A", "B"), help="сравнить снимок заданий с прогнозом для повтора")
    args = parser.parse_args()
    case = read_case()
    data, pair = case
    expected = model(case)
    jobs = read_jobs(pair[0])
    if args.snapshot:
        compare(args.snapshot, pair, expected["two_attempts"], jobs, data["slo"]["post_fast_limit_ms"])
        return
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


def read_case():
    data = read("inputs.json")
    rows = read("requests.csv")
    require(len(rows) == 4, "В requests.csv ожидаются четыре пробы с разными именами.")
    rows = {r["case"]: r for r in rows}
    first, retry = rows["first"], rows["retry"]
    require(all(first[k] and first[k] == retry[k] for k in ("key", "seller", "buyer", "checkout_id", "address_code")),
            "Проверьте запросы первой пары")
    require(first["gateway_status"] == "201" and
            0 < int(retry["after_commit_s"]) < data["idempotency_key_ttl_seconds"],
            "В этом опыте заказ принят и ключ ещё действует при повторе.")
    for row in (first, retry):
        require(row["gateway_ms"].strip().isdecimal(),
                f"В requests.csv для {row['case']} укажите в gateway_ms целое неотрицательное число миллисекунд.")
    require(all(row["client_received"] in ("yes", "no") for row in (first, retry)),
            "В client_received для first и retry укажите yes или no.")
    require(first["address_code"] != rows["changed_address"]["address_code"], "Нет пробы с новым адресом")
    require(int(rows["at_expiry"]["after_commit_s"]) == data["idempotency_key_ttl_seconds"],
            "Нет пробы на границе срока")
    return data, (first, retry)


def read_jobs(first):
    snapshots = {"before": set(), "A": set(), "B": set()}
    seen = set()
    for row in read("jobs.csv"):
        name, job = row["snapshot"], row["job_id"].strip()
        require(name in snapshots and job, "Проверьте snapshot и job_id в jobs.csv.")
        seen.add(name)
        if all(row[k] == first[k] for k in ("seller", "buyer", "checkout_id")):
            require(job not in snapshots[name], f"В снимке {name} дважды записано задание {job}.")
            snapshots[name].add(job)
    require(seen == snapshots.keys(), "В jobs.csv нужны снимки before, A и B.")
    require(len(snapshots["before"]) == 1, "До повтора в jobs.csv должно быть одно исходное задание.")
    return snapshots


def compare(name, pair, result, jobs, limit_ms):
    accepted = sum(row["gateway_status"] == "201" for row in pair)
    received = sum(row["client_received"] == "yes" for row in pair)
    print(f"requests.csv, first и retry. Шлюз вернул 201 в {accepted} из {len(pair)} случаев. "
          f"Доля ответов 201 за {limit_ms} мс или быстрее по порогу из inputs.json "
          f"составила {result['fast_events']} из {len(pair)}.")
    print(f"Из бюджета приёма за две попытки потрачено {len(pair) - accepted}, "
          f"из бюджета скорости {len(pair) - result['fast_events']}.")
    print(f"По отметкам client_received покупатель получил {received} из {len(pair)} ответов.")
    print(f"Прогноз по договорённостям Orders. Заказов {result['orders']}, исходных заданий {result['jobs']}.")
    for snapshot in ("before", name):
        ids = jobs[snapshot]
        print(f"jobs.csv, снимок {snapshot}, оформление {pair[0]['checkout_id']}. "
              f"Исходных заданий {len(ids)} ({', '.join(sorted(ids)) or 'нет'}).", flush=True)
    if len(jobs[name]) != result["jobs"] or jobs[name] != jobs["before"]:
        raise SystemExit("Нарушение. При повторе изменился набор исходных заданий.")
    print("Снимок согласуется с прогнозом. Сохранилось исходное задание.")


def model(case=None):
    data, pair = case or read_case()
    base, slo = data["baseline"], data["slo"]
    orders = base["daily_active_users"] * base["orders_per_user_day"]
    peak = orders * base["busy_fraction"] / (base["busy_hours"] * 3600)
    window = orders * slo["window_days"]
    fast = sum(int(r["gateway_status"]) == 201 and int(r["gateway_ms"]) <= slo["post_fast_limit_ms"]
               for r in pair)
    return dict(
        total_kopecks=sum(r["quantity"] * r["price_kopecks"] for r in data["lines"]),
        orders_per_day=orders, daily_rps=orders / 86400, peak_rps=peak,
        peak_in_mbps=peak * base["request_bytes"] * 8 / 1e6,
        peak_out_mbps=peak * base["response_bytes"] * 8 / 1e6,
        peak_mean_in_flight=peak * base["mean_ms"] / 1000,
        acceptance_budget=math.floor(window * (1 - slo["post_success"]) + 1e-8),
        speed_budget=math.floor(window * (1 - slo["post_fast_success"]) + 1e-8),
        downtime_seconds=slo["window_days"] * 86400 * (1 - data["time_availability"]),
        # По договорённостям повтор читает результат первой транзакции.
        two_attempts=dict(orders=1, jobs=1, fast_events=fast),
        changed_address=str, at_expiry=str,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyError as error:
        raise SystemExit(f"В исходных данных нет поля или строки {error}. Сравните имена с исходной копией.") from None
    except (TypeError, ValueError, ArithmeticError, AttributeError, IndexError) as error:
        raise SystemExit(f"Проверьте исходные данные и единицы измерения. {error}") from None
