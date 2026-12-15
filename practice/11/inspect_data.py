"""Проверка формата без вычисления ответа на задание."""
import csv
from pathlib import Path


def load():
    src = Path(__file__).with_name("incident.csv")
    intervals = {}
    with src.open(encoding="utf-8", newline="") as stream:
        for record in csv.DictReader(stream):
            key = record.pop("start_utc"), record.pop("tenant_id")
            if key in intervals:
                raise ValueError(f"Повтор строки {key}")
            values = {name: int(count) for name, count in record.items()}
            if min(values.values()) < 0:
                raise ValueError(f"Отрицательный счётчик {key}")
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
    data = load()
    print("Проверено строк", len(data))
    for seller in "AB":
        print(seller, "в 10:00", data["10:00", seller])
