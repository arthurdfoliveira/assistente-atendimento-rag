# Atalhos do projeto. `make help` lista os comandos.
# test e lint rodam com uv direto na máquina (rápido, igual ao CI);
# dev sobe a stack completa no Docker Compose.

API_DIR := apps/api
UV := cd $(API_DIR) && uv run

.DEFAULT_GOAL := help
.PHONY: help env dev down logs test lint fmt

help: ## Lista os comandos
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-6s %s\n", $$1, $$2}'

env: ## Cria o .env a partir do .env.example, se ainda não existir
	@test -f .env || (cp .env.example .env && echo ".env criado a partir do .env.example")

dev: env ## Sobe api, postgres e redis (Docker Compose)
	docker compose up --build

down: ## Derruba a stack (os dados do banco ficam no volume)
	docker compose down

logs: ## Acompanha os logs da stack
	docker compose logs -f

test: ## Roda os testes (pytest)
	$(UV) pytest

lint: ## Checa estilo, erros e tipos (ruff + mypy)
	$(UV) ruff format --check .
	$(UV) ruff check .
	$(UV) mypy app tests

fmt: ## Formata e corrige o que der automaticamente
	$(UV) ruff format .
	$(UV) ruff check --fix .
