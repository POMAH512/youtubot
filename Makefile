.PHONY: help install lint fmt test cov

help:
	@echo "install  - editable install with bot+dev extras"
	@echo "lint     - ruff check + ruff format --check"
	@echo "fmt      - ruff format (rewrite in place)"
	@echo "test     - pytest"
	@echo "cov      - pytest with coverage (fail under 80%)"

install:
	python -m pip install -e ".[bot,dev]" pytest-cov

lint:
	ruff check .
	ruff format --check .

fmt:
	ruff format .

test:
	pytest -q

cov:
	pytest --cov=youtubot --cov-report=term-missing --cov-fail-under=80
