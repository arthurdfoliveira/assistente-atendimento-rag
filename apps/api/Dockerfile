# syntax=docker/dockerfile:1

# ---- Estágio 1: instala as dependências com uv ----
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Compila bytecode na instalação (startup mais rápido) e copia em vez de linkar,
# porque o .venv vai ser levado para outro estágio.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Só os arquivos de dependência primeiro: enquanto eles não mudarem, o Docker
# reaproveita esta camada e não reinstala tudo a cada mudança de código.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---- Estágio 2: modelo de embedding, já convertido ----
# Vai dentro da imagem: a hospedagem gratuita apaga o disco a cada partida, e baixar
# 130 MB de novo deixaria o visitante esperando.
FROM python:3.12-slim AS model
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY app/__init__.py ./app/
COPY app/rag/__init__.py app/rag/embeddings.py app/rag/tokenizer.py ./app/rag/
RUN /app/.venv/bin/python -c "from app.rag.embeddings import LocalEmbedder; LocalEmbedder('/model').embed(['teste'])"

# ---- Estágio 3: imagem final, sem uv nem cache ----
FROM python:3.12-slim AS runtime

# Usuário sem privilégios: se a aplicação for comprometida, o atacante não é root.
RUN useradd --create-home --uid 1000 app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY app ./app
# A mesma imagem roda a API e as migrations
COPY alembic.ini ./
COPY migrations ./migrations

COPY --from=model --chown=app:app /model /app/.cache/embeddings

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    EMBEDDING_CACHE_DIR=/app/.cache/embeddings \
    PYDANTIC_AI_NO_BANNER=1

USER app
EXPOSE 8000

# A hospedagem escolhe a porta. `exec`: o sinal de parada chega ao uvicorn, que espera as
# respostas em andamento
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
