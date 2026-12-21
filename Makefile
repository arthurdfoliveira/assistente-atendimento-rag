# Atalhos do projeto. `make help` lista os comandos.
# test e lint rodam com uv direto na máquina (rápido, igual ao CI);
# dev sobe a stack completa no Docker Compose.

API_DIR := apps/api
UV := cd $(API_DIR) && uv run

.DEFAULT_GOAL := help
.PHONY: help env dev down logs test lint fmt telegram-webhook

help: ## Lista os comandos
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-17s %s\n", $$1, $$2}'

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
	$(UV) mypy app tests scripts

fmt: ## Formata e corrige o que der automaticamente
	$(UV) ruff format .
	$(UV) ruff check --fix .

telegram-webhook: env ## Registra o webhook no Telegram (uso: make telegram-webhook URL=https://...)
	@test -n "$(URL)" || (echo "Uso: make telegram-webhook URL=https://xxxx.trycloudflare.com" && exit 1)
	cd $(API_DIR) && uv run --env-file ../../.env python -m scripts.set_telegram_webhook "$(URL)"
