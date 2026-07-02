SHELL := /bin/bash

.PHONY: help setup db-up db-down migrate seed run dev check up down logs health

help:
	@printf "Available targets:\n"
	@printf "  make setup    - sync dependencies with uv\n"
	@printf "  make db-up    - start PostgreSQL container\n"
	@printf "  make db-down  - stop PostgreSQL container\n"
	@printf "  make migrate  - apply Alembic migrations\n"
	@printf "  make seed     - seed phones into database\n"
	@printf "  make run      - run app with uv\n"
	@printf "  make dev      - local setup + db + migrate + seed + run\n"
	@printf "  make check    - compile Python sources\n"
	@printf "  make up       - start full Docker Compose stack\n"
	@printf "  make down     - stop full Docker Compose stack\n"
	@printf "  make logs     - follow Docker Compose logs\n"
	@printf "  make health   - check FastAPI health endpoint\n"

setup:
	uv sync

db-up:
	docker compose up -d postgres

db-down:
	docker compose stop postgres

migrate:
	uv run alembic upgrade head

seed:
	uv run python -m scripts.seed_phones

run:
	uv run python -m app.main

dev: setup db-up migrate seed run

check:
	uv run python -m compileall app scripts alembic

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f app postgres

health:
	curl -fsS http://localhost:8000/health
