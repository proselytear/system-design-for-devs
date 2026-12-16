"""Проверка рабочего комплекта Orders из любой папки, без внешних сервисов."""
import argparse
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_registry():
    registry = (DOCS / "adr/README.md").read_text(encoding="utf-8")
    per_module = [1, 1, 3, 3, 4, 0, 4, 3, 4, 4, 4]
    expected = [m for m, count in enumerate(per_module, start=1) for _ in range(count)]
    rows = []
    seen = set()
    for line in registry.splitlines():
        cells = [s.strip() for s in line.strip().strip("|").split("|", 2)]
        if len(cells) < 3 or not re.fullmatch(r"М\d+", cells[0]):
            continue
        module = int(cells[0][1:])
        require(1 <= module <= len(per_module), f"Неизвестный модуль Orders {cells[0]}")
        link = re.fullmatch(r"\[([0-9]+)\]\([^)]+\)", cells[1])
        label = link.group(1) if link else cells[1]
        require(re.fullmatch(r"[0-9]{3}|[1-9][0-9]{3,}", label), f"Номер ADR в строке {cells[0]}")
        number = int(label)
        require(number not in seen, f"Номер ADR-{label} встречается дважды")
        seen.add(number)
        if number >= 100:
            continue
        require(1 <= number <= len(expected), f"Для дополнительного решения вместо ADR-{label} возьмите номер от 100")
        rows.append((module, number))
    require(rows == [(m, i) for i, m in enumerate(expected, start=1)], "Нумерация решений Orders")
    print("PASS 31 тема ADR. В М6 проверяем 008, в М8 возвращаемся к 007.", flush=True)


def check_trace(slo, show_results=False):
    with (ROOT / "fixtures/order-100.csv").open(encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src))
    actions = ("Submit Created201 OrderCreated StockReserved PaymentRequested Authorized "
               "PaymentCaptured StockCommitted OrderConfirmed Accepted").split()
    require(len(rows) == len(actions), "Количество событий O-100")
    previous = -1
    versions = {0: "", 1: "PENDING", 2: "RESERVED", 3: "PAYMENT_PENDING", 4: "CONFIRMED"}
    for i, row in enumerate(rows):
        step = f"E{i+1}"
        require(row["step"] == step and row["action"] == actions[i], f"{step}. Событие")
        require(row["order_id"] == "100", f"{step}. Неизвестный заказ")
        time = int(row["at_ms"])
        require(time > previous, f"{step}. Время события")
        previous = time
        version = [0, 1, 1, 2, 3, 3, 3, 3, 4, 4][i]
        require(int(row["version"]) == version and row["order_status"] == versions[version],
                f"{step}. Версия и статус заказа")
        stock = ["", "", "PENDING"] + ["RESERVED"] * 4 + ["COMMITTED"] * 3
        payment = [""] * 4 + ["PENDING", "AUTHORIZED"] + ["CAPTURED"] * 4
        require(row["reservation_status"] == stock[i], f"{step}. Резерв")
        require(row["payment_status"] == payment[i], f"{step}. Платёж")
    t = [int(row["at_ms"]) for row in rows]
    require(t[1]-t[0] <= slo["post_fast_limit_ms"], "Медленный приём заказа")
    require(t[6]-t[4] <= 1000*slo["payment_limit_seconds"], "Опоздала оплата")
    require(t[9]-t[8] <= 1000*slo["notification_limit_seconds"], "Опоздало письмо")
    if show_results:
        print(f"PASS O-100. Приём {t[1]-t[0]} мс, оплата {t[6]-t[4]} мс, "
              f"уведомление {t[9]-t[8]} мс. Это одна покупка.", flush=True)
    else:
        print("PASS O-100. Журнал и сроки проверены.", flush=True)


def check_links():
    count = 0
    for doc in ROOT.rglob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("#"):
                continue
            path = doc.parent / target.split("#")[0]
            require(path.exists(), f"Ссылка из {doc.name} не найдена. {target}")
            count += 1
    render = DOCS / "diagrams/sequence/acceptance.svg"
    texts = " ".join(ET.parse(render).getroot().itertext())
    require("Покупатель" in texts and "/orders/71" in texts and "COMMIT" in texts,
            "В примере не виден путь заказа 71")
    print(f"PASS Ссылок внутри комплекта {count}. Пример схемы доступен.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show-results", action="store_true",
                        help="После своего расчёта показать времена O-100 и таблицу двух прогонов S3")
    args = parser.parse_args()
    data = json.loads((DOCS / "requirements/inputs.json").read_text(encoding="utf-8"))
    check_links()
    check_registry()
    check_trace(data["slo"], args.show_results)
    quiet = {} if args.show_results else {"compare_load.py": ["--check-only"], "check_states.py": ["-q"]}
    for filename in ("check_numbers.py", "compare_load.py", "check_states.py", "check_incident.py"):
        command = [sys.executable, "-B", str(ROOT / "tools" / filename), *quiet.get(filename, [])]
        subprocess.run(command, cwd=ROOT, check=True)
    print("PASS Все проверки учебного комплекта Orders завершены.")
