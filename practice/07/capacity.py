"""Исходные дроби сохраняются до вывода результатов."""
import argparse
import csv
from fractions import Fraction
from pathlib import Path


def hit_ratio(value):
    try:
        ratio = Fraction(value)
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError("Укажите долю от 0 до 1, например 0.9 или 9/10.") from None
    if not 0 <= ratio <= 1:
        raise argparse.ArgumentTypeError("Доля попаданий должна быть от 0 до 1.")
    return ratio


def report(key, rate, duration):
    print(key, "заказов", rate * duration,
          "POST/с", round(float(rate), 5), "чтений/с", round(float(30 * rate), 5))


def run(service, hit):
    with Path(__file__).with_name("workload.csv").open(encoding="utf-8") as data:
        rows = {r["interval"]: r for r in csv.DictReader(data)}
    seconds = {k: int(v["seconds"]) for k, v in rows.items()}
    daily = 2_000_000 * Fraction(1, 5)
    sale = daily / seconds["daily"] * Fraction(int(rows["sale"]["factor_num"]),
                                               int(rows["sale"]["factor_den"]))
    first_hour = sale * seconds["sale"]
    later = (daily - first_hour) / seconds["after"]
    test = Fraction(rows["test"]["input_posts_per_second"])
    assert seconds["sale"] + seconds["after"] == seconds["daily"]
    assert daily == first_hour + later * seconds["after"]
    for key, rate in [("daily", daily / seconds["daily"]), ("sale", sale), ("after", later)]:
        report(key, rate, seconds[key])
    print("Тест, отправлено POST", test * seconds["test"])
    for key, rate in [("Распродажа", sale), ("Тест", test)]:
        print(key, "мощность при 70%, POST/с", round(float(rate / Fraction(7, 10)), 4))
    waiting = max(0, first_hour - service * seconds["sale"])
    print("Ждут к концу первого часа", waiting)
    print("Ожидание в конце очереди, с", float(Fraction(waiting, service)))
    if service > later:
        print("До погашения долга, с", round(float(waiting / (service - later)), 4))
    else:
        print("После первого часа долг не исчезнет")
    print("К источникам, чтений/с", round(float(sale * (6 + 24 * (1 - hit))), 4))
    for days in (90, 365, 5 * 365):
        useful_gb = daily * days * (600 + 4 * 150) / 10**9
        print("Дней", days, "ГБ на копию", float(useful_gb), "ГБ на три", float(3 * useful_gb))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--service", type=int, default=50, help="обработано за секунду")
    parser.add_argument("--hit", type=hit_ratio, default=Fraction(9, 10), help="доля попаданий от 0 до 1")
    args = parser.parse_args()
    if args.service <= 0:
        parser.error("Мощность должна быть положительной.")
    run(args.service, args.hit)
