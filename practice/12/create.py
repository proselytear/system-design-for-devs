"""Стартовый комплект М12. Создание только отсутствующих файлов в final/."""
import argparse
from pathlib import Path


SOURCE = Path(__file__).resolve().parent
CASES = ("wallet", "delivery", "booking", "analytics", "own")


def documents(case):
    template = SOURCE / "template"
    docs = {p.relative_to(template): p.read_bytes() for p in sorted(template.rglob("*"))
            if p.is_file() and p.suffix in (".md", ".yaml", ".puml")}
    for ext in ([".md", "-lab.md"] if case == "own" else [".md", ".csv", "-lab.md", ".py"]):
        source = SOURCE / "inputs" / (case + ext)
        docs[Path("fixtures", source.name)] = source.read_bytes()
    return docs


def create(case, repo):
    if case not in CASES:
        raise ValueError("Такого варианта нет")
    repo = repo.expanduser().resolve(strict=True)
    if not repo.is_dir():
        raise ValueError("Укажите существующий каталог своей копии проекта")
    final = repo / "final"
    docs = documents(case)
    # Отказываемся от перехода по ссылкам внутри дерева назначения.
    for rel in docs:
        target = final
        for part in (*rel.parts, None):
            if target.is_symlink():
                raise ValueError(f"В пути есть символьная ссылка {target}")
            if target.exists() and (target.is_file() != (part is None)):
                raise ValueError(f"Путь уже занят другим типом объекта {target}")
            if part is not None:
                target = target / part
    for other in CASES:
        if other != case and any((final / "fixtures" / (other + ext)).exists()
                                 for ext in (".md", ".csv", "-lab.md", ".py")):
            raise ValueError(f"В final уже есть материалы {other}. Выберите другую копию проекта")
    made, skipped = [], []
    for rel, content in docs.items():
        dest = final / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with dest.open("xb") as output:
                output.write(content)
        except FileExistsError:
            skipped.append(rel)
        else:
            made.append(rel)
    print(f"{final}  Создано файлов {len(made)}. Оставлено без изменений {len(skipped)}.")
    print("Откройте final/review.md и final/fixtures/" + case + ".md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Подготовка final/ без замены файлов")
    parser.add_argument("case", choices=CASES, help="Система для итогового проекта")
    parser.add_argument("repo", type=Path, help="Существующий каталог своей копии репозитория")
    args = parser.parse_args()
    try:
        create(args.case, args.repo)
    except (OSError, ValueError) as error:
        parser.error(str(error))
