# Atalhos do projeto. `make help` lista os comandos.
# test e lint rodam com uv direto na máquina (rápido, igual ao CI). Os testes de
# integração sobem um Postgres descartável, então test precisa do Docker;
# dev sobe a stack completa no Docker Compose.

API_DIR := apps/api
UV := cd $(API_DIR) && uv run
WEB_DIR := apps/web
NPM := cd $(WEB_DIR) && npm run --silent
NICHO ?= academia
# Qual banco e quais chaves usar: ENV_FILE=.env.producao fala com o que está no ar
ENV_FILE ?= .env
# Sem o anúncio que o PydanticAI imprime na primeira execução
export PYDANTIC_AI_NO_BANNER := 1

.DEFAULT_GOAL := help
.PHONY: help env db dev down logs test test-unit test-integration test-web lint lint-api lint-web fmt tipos seed busca eval-busca conversa evals evals-readme agendamentos atendimentos usuario migrate migration telegram-webhook whatsapp-sandbox

help: ## Lista os comandos
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-18s %s\n", $$1, $$2}'

env: ## Cria o .env a partir do .env.example, se ainda não existir
	@test -f .env || (cp .env.example .env && echo ".env criado a partir do .env.example")
	@grep -q '^JWT_SECRET=.' .env || (python3 -c "import secrets; print('\n# Assina a sessão do painel. Gerado por make env\nJWT_SECRET=' + secrets.token_urlsafe(48))" >> .env && echo "JWT_SECRET gerado no .env")

db: env ## Sobe só o banco e espera ele ficar pronto
	@docker compose up -d --wait postgres >/dev/null 2>&1 || \
		(echo "O banco não subiu. Abra o Docker Desktop, espere 'Engine running' e tente de novo." && exit 1)

dev: env ## Sobe tudo: api, worker, painel, postgres e redis (Docker Compose)
	docker compose up --build

down: ## Derruba a stack (os dados do banco ficam no volume)
	docker compose down

logs: ## Acompanha os logs da stack
	docker compose logs -f

test: test-web ## Roda todos os testes (precisa do Docker aberto)
	$(UV) pytest

test-unit: ## Roda só os testes unitários (sem Docker)
	$(UV) pytest tests/unit

test-integration: ## Roda só os testes com Postgres real (testcontainers)
	$(UV) pytest tests/integration

test-web: $(WEB_DIR)/node_modules ## Roda os testes das telas (sem Docker)
	$(NPM) test

lint: lint-api lint-web ## Checa estilo, erros e tipos da API e do painel

lint-web: $(WEB_DIR)/node_modules ## eslint + tsc
	$(NPM) lint

# Instala só quando o package-lock.json muda
$(WEB_DIR)/node_modules: $(WEB_DIR)/package-lock.json
	cd $(WEB_DIR) && npm ci
	@touch $@

tipos: $(WEB_DIR)/node_modules ## Gera os tipos do painel a partir da API
	$(UV) python -m scripts.export_openapi ../web/openapi.json
	$(NPM) types

lint-api: ## ruff + mypy
	$(UV) ruff format --check .
	$(UV) ruff check .
	$(UV) mypy app tests scripts migrations

fmt: ## Formata e corrige o que der automaticamente
	$(UV) ruff format .
	$(UV) ruff check --fix .
	$(NPM) format

migrate: db ## Aplica as migrations no banco local
	cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) alembic upgrade head

migration: db ## Cria uma migration pela diferença entre modelos e banco (uso: make migration m="descrição")
	@test -n "$(m)" || (echo 'Uso: make migration m="descrição"' && exit 1)
	cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) alembic revision --autogenerate -m "$(m)"
	@echo "Revise o arquivo gerado antes de aplicar: o autogenerate não enxerga tudo."

seed: migrate ## Carrega o negócio e os documentos no banco (uso: make seed ou make seed NICHO=academia)
	cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.seed ../../seed/$(NICHO)

busca: db ## Mostra o que a busca encontra (uso: make busca Q="tem estacionamento?")
	@test -n "$(Q)" || (echo 'Uso: make busca Q="tem estacionamento?"' && exit 1)
	@cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.search "$(Q)"

eval-busca: db ## Mede a busca com as perguntas dos evals (sem LLM, de graça)
	@cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.eval_search ../../evals/perguntas.yaml ../../evals/busca.yaml

conversa: db ## Conversa com o bot no terminal, sem Telegram (gasta a cota do LLM)
	@cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.chat

EVALS := $(addprefix ../../evals/,$(addsuffix .yaml,novas perguntas conversas ataques))

evals: db ## Avalia o agente com o LLM real (uso: make evals, make evals TAGS=planos, make evals SALVAR=1)
	@cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.run_evals $(EVALS) --tags "$(TAGS)" \
		--respostas ../../.cache/evals/respostas.md $(if $(SALVAR),--salvar ../../evals/resultados) $(if $(RESUMO),--resumo "$(RESUMO)")

evals-readme: ## Põe no README a nota de uma rodada (uso: make evals-readme RESULTADO=evals/resultados/2026-12-28.json)
	@test -n "$(RESULTADO)" || (echo "Uso: make evals-readme RESULTADO=evals/resultados/<data>.json" && exit 1)
	@$(UV) python -m scripts.eval_report "$(abspath $(RESULTADO))"

agendamentos: db ## Lista as reservas confirmadas que estão no banco
	@docker compose exec -T postgres psql -U app -d app -c "select r.name as recurso, to_char(s.starts_at at time zone 'America/Sao_Paulo', 'DD/MM HH24:MI') as quando, b.customer_name as cliente, b.channel as canal from bookings b join slots s on s.id = b.slot_id join resources r on r.id = s.resource_id where b.status = 'confirmed' order by s.starts_at"

atendimentos: db ## Lista quem está esperando um atendente
	@docker compose exec -T postgres psql -U app -d app -c "select c.customer_name as cliente, c.channel as canal, h.reason as motivo, to_char(h.created_at at time zone 'America/Sao_Paulo', 'DD/MM HH24:MI') as desde, (select left(m.content, 60) from messages m where m.conversation_id = c.id and m.role = 'customer' order by m.created_at desc limit 1) as ultima_mensagem from handoffs h join conversations c on c.id = h.conversation_id where h.resolved_at is null order by h.created_at"

usuario: migrate ## Cria ou troca a senha de um usuário do painel (uso: make usuario EMAIL=voce@exemplo.com)
	@test -n "$(EMAIL)" || (echo 'Uso: make usuario EMAIL=voce@exemplo.com' && exit 1)
	@cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.create_user "$(EMAIL)"

telegram-webhook: env ## Registra o webhook no Telegram (uso: make telegram-webhook URL=https://...)
	@test -n "$(URL)" || (echo "Uso: make telegram-webhook URL=https://xxxx.trycloudflare.com" && exit 1)
	cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.set_telegram_webhook "$(URL)"

whatsapp-sandbox: env ## Liga o WhatsApp de testes da 360dialog (uso: make whatsapp-sandbox URL=https://...)
	@test -n "$(URL)" || (echo "Uso: make whatsapp-sandbox URL=https://xxxx.trycloudflare.com" && exit 1)
	cd $(API_DIR) && uv run --env-file ../../$(ENV_FILE) python -m scripts.set_whatsapp_sandbox_webhook "$(URL)"
