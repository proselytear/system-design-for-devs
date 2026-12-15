"""Сверка бронирований одной аудитории. Время в минутах от полуночи."""
import after
import before


def main():
    first = (540, 600)
    second = (600, 660)
    if before.available(first, second) is not False:
        raise SystemExit("В прежней версии не воспроизвёлся отказ на стыке")
    print("Прежняя версия отклонила стык в 10:00, замечание воспроизведено.")
    tests = [
        (first, second, True),
        (second, first, True),
        (first, (599, 660), False),
        (first, (545, 570), False),
        (first, (610, 630), True),
    ]
    for booked, requested, expected in tests:
        result = after.available(booked, requested)
        if result is not expected:
            raise SystemExit(f"Ошибка для {booked}, {requested}. Ожидалось {expected}, получено {result}")
        print("Проверено", booked, requested, "свободно" if result else "есть пересечение")
    print("Все пять проверок исправления пройдены.")


if __name__ == "__main__":
    main()
