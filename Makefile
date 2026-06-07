PYTHON ?= python3
VENV ?= .venv
PIP = $(PYTHON) -m pip
PYTHON_VENV = $(VENV)/bin/python3
PIP_VENV = $(VENV)/bin/pip

.DEFAULT_GOAL := help

.PHONY: help venv install deps test lint fmt run docker-up docker-down docker-build frontend-install frontend-build migrate

help:
	@echo "Usage: make <target>"
	@echo "Targets:"
	@echo "  help              Show this help message"
	@echo "  venv              Create the Python virtual environment"
	@echo "  install           Install Python dependencies into $(VENV)"
	@echo "  deps              Alias for install"
	@echo "  test              Run pytest"
	@echo "  lint              Run ruff checks"
	@echo "  fmt               Format code with ruff"
	@echo "  run               Start the FastAPI app with uvicorn"
	@echo "  migrate           Apply Alembic migrations"
	@echo "  frontend-install  Install frontend npm dependencies"
	@echo "  frontend-build    Build the frontend app"
	@echo "  docker-up         Start services with Docker Compose"
	@echo "  docker-down       Stop Docker Compose services"
	@echo "  docker-build      Build Docker Compose services"

venv:
	$(PYTHON) -m venv $(VENV)
	$(PYTHON_VENV) -m pip install --upgrade pip setuptools wheel

install: venv
	$(PIP_VENV) install -r requirements.txt

deps: install

test: install
	$(PYTHON_VENV) -m pytest

lint: install
	$(PYTHON_VENV) -m ruff check .

fmt: install
	$(PYTHON_VENV) -m ruff format .

run: install
	$(PYTHON_VENV) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

migrate: install
	$(PYTHON_VENV) -m alembic upgrade head

frontend-install:
	npm install --prefix frontend

frontend-build: frontend-install
	npm run build --prefix frontend

docker-up:
	docker compose up --build

docker-down:
	docker compose down

docker-build:
	docker compose build
