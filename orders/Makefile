PYTHON ?= python3
PLANTUML ?= plantuml

.PHONY: check check-diagrams render-diagrams
check:
	$(PYTHON) -B tools/check_course.py

check-diagrams:
	$(PLANTUML) -checkonly "docs/diagrams/**/*.puml"

render-diagrams:
	$(PLANTUML) -tsvg "docs/diagrams/**/*.puml"
