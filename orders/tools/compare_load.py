"""Два синхронных прогона S3. Время модельное, HTTP-запросов нет."""
import argparse
import json
from collections import deque
from pathlib import Path
from typing import NamedTuple


DOCS = Path(__file__).resolve().parents[1] / "docs"
DEFAULT_LIMIT = 20


class Result(NamedTuple):
    arrivals: int
    peak: int
    pending: int
    created: int
    rejected: int
    fast: int


def simulate(rate, seconds, duration_ms, fast_ms, limit):
    """Равномерные поступления, один клиент, одинаковое время каждого принятого POST."""
    for value in (rate, seconds, duration_ms, fast_ms, limit):
        if type(value) is not int or value <= 0:
            raise ValueError("Для прогона нужны положительные целые параметры")

    # В одной миллисекунде rate делений. Два соседних входа разделяют ровно
    # 1000 делений даже при 60 POST/с, без округления интервала до 17 мс.
    arrivals = rate * seconds
    end = arrivals * 1000
    duration = duration_ms * rate
    finishes = deque()
    created = rejected = peak = 0
    for now in range(0, end, 1000):
        while finishes and finishes[0] <= now:
            finishes.popleft()
        if len(finishes) == limit:
            rejected += 1
            continue
        finishes.append(now + duration)
        peak = max(peak, len(finishes))
        # Принятый запрос обязательно получит 201, в том числе после конца подачи.
        created += 1

    pending = sum(t > end for t in finishes)
    fast = created if duration_ms <= fast_ms else 0
    # Независимая сверка по числу периодов между поступлениями, занятых одним POST.
    period = (duration + 999) // 1000
    groups, tail = divmod(arrivals, period)
    expected = groups * min(limit, period) + min(limit, tail)
    if created != expected or created + rejected != arrivals or peak > limit:
        raise ValueError("Счётчики разошлись с расчётом по группам поступлений")
    return Result(arrivals, peak, pending, created, rejected, fast)


def table_row(provider, duration, result):
    def share(count):
        return f"{count / result.arrivals:.4%}".replace(".", ",")

    values = (provider, duration, result.peak, result.created - result.pending,
              result.pending, result.created, result.rejected)
    cells = [f"{value:,}".replace(",", " ") for value in values]
    return "| " + " | ".join(cells + [share(result.rejected), share(result.fast)]) + " |"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help="Сколько POST от одного клиента допускается одновременно")
    parser.add_argument("--check-only", action="store_true", help="Проверить модель без печати таблицы")
    args = parser.parse_args()
    limit = args.limit
    if limit <= 0:
        parser.error("Укажите положительный предел одновременных запросов")
    inputs = json.loads((DOCS / "requirements" / "inputs.json").read_text(encoding="utf-8"))
    load, growth = inputs["load_test"], inputs["growth"]
    rate, seconds = load["posts_per_second"], load["minutes"] * 60
    fast_ms = inputs["slo"]["post_fast_limit_ms"]
    if not args.check_only:
        print(f"S3. {rate} POST/с за {seconds} с, всего {rate * seconds}, предел {limit}.")
        print("| Банк, мс | POST, мс | Максимум в работе | 201 к концу | В работе на границе |"
              f" Всего 201 | Всего 429 | Доля 429 | Доля 201 ≤ {fast_ms} мс |")
    for field in ("s3_provider_ms", "s3_slow_provider_ms"):
        provider = growth[field]
        duration = growth["s3_fixed_ms"] + provider
        result = simulate(rate, seconds, duration, fast_ms, limit)
        row = table_row(provider, duration, result)
        if not args.check_only:
            print(row)
        if limit == DEFAULT_LIMIT:
            lines = (DOCS / "m3" / "replay.md").read_text(encoding="utf-8").splitlines()
            if lines.count(row) != 1:
                raise ValueError("Сверьте результаты с таблицей в docs/m3/replay.md")
    print("PASS Оба прогона совпали с расчётом по группам поступлений.")


if __name__ == "__main__":
    main()
