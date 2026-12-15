"""Проверка формата без вычисления ответа на задание."""
import csv
from pathlib import Path


COUNTERS = ("post_total", "post_ok", "post_ok_800ms", "attempts",
            "captured_30s", "declined_30s", "open_at_cutoff")


def load():
    src = Path(__file__).with_name("incident.csv")
    intervals = {}
    with src.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        fields = rows.fieldnames or []
        if sorted(fields) != sorted(("start_utc", "tenant_id", *COUNTERS)):
            raise ValueError("Проверьте названия столбцов в incident.csv. Разделитель полей должен быть запятой.")
        for record in rows:
            if None in record or None in record.values():
                raise ValueError(f"Неверное число полей в строке {rows.line_num}")
            key = record["start_utc"].strip(), record["tenant_id"].strip()
            if key in intervals:
                raise ValueError(f"Повтор строки {key}")
            values = {}
            for name in COUNTERS:
                count = record[name].strip()
                if not count.isascii() or not count.isdecimal():
                    raise ValueError(f"Строка {rows.line_num}, поле {name}. Нужно целое число от нуля.")
                values[name] = int(count)
            if not values["post_total"] >= values["post_ok"] >= values["post_ok_800ms"]:
                raise ValueError(f"Проверьте счётчики POST в {key}")
            if (values["captured_30s"] + values["declined_30s"] +
                    values["open_at_cutoff"] > values["attempts"]):
                raise ValueError(f"Проверьте попытки в {key}")
            intervals[key] = values
    expected = {(f"10:{m:02}", tenant) for m in range(0, 60, 5) for tenant in "AB"}
    if set(intervals) != expected:
        raise ValueError("Ожидаются два продавца и все двенадцать интервалов")
    return intervals


if __name__ == "__main__":
    try:
        data = load()
    except (OSError, ValueError, csv.Error) as error:
        raise SystemExit(f"Проверка incident.csv остановлена. {error}") from None
    print("Проверено строк", len(data))
    for seller in "AB":
        print(seller, "в 10:00", data["10:00", seller])
