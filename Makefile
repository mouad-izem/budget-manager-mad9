.PHONY: install test lint demo serve docker

install:
	pip install -e ".[dev]"

test:
	pytest --cov=budgetma --cov-report=term-missing

lint:
	ruff check .

demo:
	budget --db demo.db seed && budget --db demo.db serve

serve:
	budget serve

docker:
	docker compose up --build
