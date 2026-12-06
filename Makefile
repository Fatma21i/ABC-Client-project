.PHONY: install rebuild all train test lint dashboard add-month status

install:
	pip install -r requirements-dev.txt

# One command: download -> validate -> warehouse -> marts -> EDA -> diagnostics (NFR-01)
rebuild all:
	python -m fleetsense.cli all

train:
	python -m fleetsense.cli train

test:
	pytest --cov=fleetsense --cov-report=term-missing

lint:
	ruff check .

dashboard:
	streamlit run app_dashboard.py

# make add-month MONTH=2025-01
add-month:
	python -m fleetsense.cli add-month $(MONTH)

status:
	python -m fleetsense.cli status
