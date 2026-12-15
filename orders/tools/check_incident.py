"""Проверка исходной выборки М11. Отчёт и файлы студента не изменяются."""
import csv
from hashlib import sha256
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "docs" / "m11" / "incident.csv"
FIELDS = ("post_total", "post_ok", "post_ok_800ms", "attempts",
          "captured_30s", "declined_30s", "open_at_cutoff")
SLOTS = {f"10:{minute:02}" for minute in range(0, 60, 5)}
# Это фиксированные данные занятия. Порядок строк и оформление полей CSV могут меняться.
EXPECTED = "31462e86c67ec2ae49c860c6aebcf7de849f53ad69fb5d081bffb948f92c7ece"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load():
    rows = {}
    with SOURCE.open(encoding="utf-8-sig", newline="") as src:
        data = csv.reader(src, strict=True)
        check(next(data, None) == ["start_utc", "tenant_id", *FIELDS],
              "Проверьте заголовок incident.csv")
        for record in data:
            if not record:
                continue
            line = data.line_num
            check(len(record) == len(FIELDS) + 2, f"Неверное число полей в строке {line}")
            slot, seller, *values = (field.strip() for field in record)
            check(slot in SLOTS and seller in ("A", "B"),
                  f"Неизвестный интервал или продавец в строке {line}")
            check((slot, seller) not in rows, f"Повтор интервала {slot} у продавца {seller}")
            check(all(v.isascii() and v.isdecimal() for v in values),
                  f"В строке {line} нужны целые неотрицательные счётчики")
            counts = tuple(map(int, values))
            total, ok, fast, attempts, captured, declined, pending = counts
            check(total >= ok >= fast, f"Проверьте счётчики POST в строке {line}")
            check(attempts >= captured + declined + pending,
                  f"Проверьте счётчики оплаты в строке {line}")
            rows[slot, seller] = counts
    missing = {(slot, seller) for slot in SLOTS for seller in ("A", "B")} - rows.keys()
    check(not missing, f"Пропущены интервалы продавцов {sorted(missing)}")
    return rows


def main():
    rows = load()
    # Сравниваем значения после разбора. Переносы строк, BOM и кавычки на сверку не влияют.
    canonical = "\n".join(",".join((slot, seller, *map(str, counts)))
                          for (slot, seller), counts in sorted(rows.items()))
    check(sha256(canonical.encode("ascii")).hexdigest() == EXPECTED,
          "Изменились значения в incident.csv. Сверьте файл с practice/11/incident.csv в учебном репозитории.")
    print(f"PASS Исходные данные М11. Проверено {len(rows)} строк по двум продавцам.")
    print("Для самопроверки сопоставьте выводы отчёта с обеими трассами и счётчиками.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, csv.Error) as error:
        raise SystemExit(f"Проверка М11 остановлена. {error}") from None
