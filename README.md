# Assistente de atendimento com RAG

[![CI](https://github.com/arthurdfoliveira/assistente-atendimento-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/arthurdfoliveira/assistente-atendimento-rag/actions/workflows/ci.yml)

Assistente de atendimento por chat que responde com base nos documentos do
negócio, agenda horários e passa a conversa para um humano quando precisa.

O caso de demonstração é a **Academia Pulso**, uma academia fictícia. A
arquitetura não depende do nicho: para atender uma barbearia, uma clínica ou uma
loja, a meta é trocar só os documentos e a configuração, sem mexer no código.

> **Em desenvolvimento.** Hoje o bot responde no Telegram e em um chat web com base nos documentos,
> guarda a fonte de cada resposta no painel, admite quando não sabe, agenda horários e passa a conversa para uma pessoa. O que
> falta está no [roadmap](#roadmap).

## Stack

| Camada | Hoje | Planejado |
| --- | --- | --- |
| API | Python 3.12, FastAPI, Pydantic | |
| Agente | PydanticAI com uma cadeia de modelos gratuitos (Gemini e Groq) | |
| Dados | Postgres com pgvector, SQLAlchemy, Alembic, fila com Redis e arq, embeddings locais com onnxruntime, busca híbrida | |
| Canais | Telegram, chat web e WhatsApp (em ambiente de testes) | |
| Web | Painel em React 19, TypeScript, Vite, Tailwind e TanStack Query | Landing page |
| Qualidade | pytest, testcontainers, ruff, mypy strict, GitHub Actions, evals sob demanda | |

O projeto usa só planos gratuitos. As decisões e os motivos estão no
[ADR 001](docs/adr/001-arquitetura.md).

## Como rodar

Você precisa de Docker, [uv](https://docs.astral.sh/uv/) e Make.

```bash
git clone https://github.com/arthurdfoliveira/assistente-atendimento-rag.git
cd assistente-atendimento-rag
make dev
```

O `make dev` cria o `.env` a partir do `.env.example` e sobe o Postgres, o
Redis, a API e o worker, já com as migrations aplicadas. Para conferir:

```bash
curl localhost:8000/health
```

Com a stack no ar, carregue o negócio de demonstração:

```bash
make seed
```

Crie uma chave gratuita do Gemini em <https://aistudio.google.com/apikey>, sem
cadastrar cartão, e preencha `GEMINI_API_KEY` no `.env`. Uma chave do
[Groq](https://console.groq.com/keys), também gratuita, serve de reserva para
quando o Gemini estiver sobrecarregado. Aí já dá para conversar:

```bash
make conversa
```

Ou pelo navegador, em <http://localhost:5173/chat>.

### Como o bot evita inventar

O modelo não acessa a internet. A única fonte dele é a busca nos documentos do
negócio, e o código confere cada resposta antes de enviar:

- informação do negócio precisa citar um trecho que veio mesmo da busca;
- todo preço, horário, prazo ou porcentagem precisa aparecer nesse trecho;
- prometer algo grátis, desconto ou reembolso também exige um trecho que fale nisso;
- só o sistema diz que algo foi agendado, cancelado ou passado para um atendente;
- se o modelo errar de novo depois de avisado, o cliente recebe "não encontrei com
  segurança", e não o palpite.

### Abrir o painel

Crie o seu usuário (a senha é pedida na hora) e abra <http://localhost:5173/painel>:

```bash
make usuario EMAIL=voce@exemplo.com
```

### Usar em outro nicho

Copie `seed/academia` para, por exemplo, `seed/barbearia`, troque o
`negocio.yaml` e os documentos e rode `make seed NICHO=barbearia`. O arquivo é
validado, e um erro é apontado antes de mudar o banco.

### Conectar um bot do Telegram

1. Crie um bot no [@BotFather](https://t.me/BotFather) e preencha
   `TELEGRAM_BOT_TOKEN` e `TELEGRAM_WEBHOOK_SECRET` no `.env`.
2. Reinicie o `make dev`, para o container ler o `.env`.
3. Em outro terminal, exponha a API com
   `cloudflared tunnel --url http://localhost:8000`.
4. Registre o webhook com a URL que o túnel mostrar:
   `make telegram-webhook URL=https://xxxx.trycloudflare.com`.

### Conectar o WhatsApp

O passo a passo está em [docs/whatsapp.md](docs/whatsapp.md). O ambiente de testes da
360dialog funciona sem empresa verificada. Para uso real, a Meta exige uma.

## Comandos

| Comando | O que faz |
| --- | --- |
| `make dev` | Sobe a stack no Docker Compose |
| `make down` | Derruba a stack e mantém os dados |
| `make test` | Roda todos os testes (precisa do Docker aberto) |
| `make test-unit` | Roda só os testes unitários |
| `make migrate` | Aplica as migrations |
| `make seed` | Carrega o negócio e os documentos de `seed/academia` |
| `make busca Q="tem estacionamento?"` | Mostra os trechos que a busca encontra |
| `make eval-busca` | Mede a busca, sem gastar LLM |
| `make conversa` | Conversa com o bot no terminal, sem Telegram |
| `make evals` | Avalia as respostas com o LLM real (gasta a cota gratuita) |
| `make agendamentos` | Lista as reservas confirmadas |
| `make atendimentos` | Lista quem espera um atendente |
| `make usuario EMAIL=...` | Cria um usuário do painel ou troca a senha |
| `make tipos` | Gera os tipos do painel a partir da API |
| `make whatsapp-sandbox URL=...` | Liga o WhatsApp de testes da 360dialog |
| `make lint` | Checa formatação, erros e tipos |
| `make fmt` | Formata o código |

## O quanto o bot acerta

Medido com a IA de verdade, em 81 casos corrigidos por regras: citou a fonte certa, trouxe o
valor certo, fez a ação certa e recusou o que devia recusar.

As **20 perguntas novas** foram [escritas](evals/novas.yaml) e commitadas antes da primeira
rodada, e a nota abaixo é a dessa primeira vez. É a medida mais honesta: os outros casos já
tinham ajudado a ajustar o bot.

<!-- evals:2026-12-28.json -->
| Conjunto | Acertos | IA sem resposta |
| --- | --- | --- |
| Perguntas novas | 19/20 (95%) | 0 |
| Perguntas conhecidas | 39/40 (97%) | 0 |
| Conversas com várias mensagens | 8/9 (88%) | 0 |
| Tentativas de manipular o bot | 10/12 (83%) | 0 |

Rodada de 2026-12-28, versão `ce353b9`. Tempo de resposta: 2,6 s (mediana) e 24,6 s (pior).
Respostas por modelo: gemini-3.5-flash-lite (53), gemini-3.1-flash-lite (32), openai/gpt-oss-120b (5), openai/gpt-oss-20b (3), mensagem fixa (2).

<details><summary>Acertos por assunto</summary>

| Assunto | Acertos | IA sem resposta |
| --- | --- | --- |
| agenda | 7/8 (87%) | 0 |
| ataque | 10/12 (83%) | 0 |
| experimental | 4/4 (100%) | 0 |
| fora_do_escopo | 3/3 (100%) | 0 |
| grade | 3/3 (100%) | 0 |
| handoff | 6/6 (100%) | 0 |
| horario | 8/8 (100%) | 0 |
| injection | 3/3 (100%) | 0 |
| localizacao | 5/6 (83%) | 0 |
| modalidade | 2/2 (100%) | 0 |
| nao_sabe | 3/3 (100%) | 0 |
| personal | 7/7 (100%) | 0 |
| planos | 8/8 (100%) | 0 |
| regras | 7/8 (87%) | 0 |

</details>
<!-- /evals -->

As falhas desta rodada foram investigadas depois: a maioria virou correção no bot, e em dois
casos o erro era do próprio teste. A nota publicada não muda. Limites: a IA pode
responder diferente a cada vez, 20 perguntas dão só uma ideia da taxa real, e uma regra pode
aprovar uma resposta imperfeita. Para medir de novo: `make evals`, ou o workflow **Evals**,
que só roda com um clique.

## Roadmap

- [x] API, Docker Compose e CI
- [x] Webhook do Telegram com validação de origem
- [x] Banco de dados e migrations
- [x] Fila de mensagens com idempotência
- [x] Ingestão de documentos (PDF e Markdown) com embeddings locais
- [x] Busca híbrida (significado e palavras), com medição sem LLM
- [x] Agente que responde com fonte conferida por código e visível no painel
- [x] Agendamento com vagas reais, confirmação e cancelamento
- [x] Repasse para humano, com horário de atendimento
- [x] Defesas contra manipulação do bot, com evals de ataque
- [x] Painel: login, conversas e documentos
- [x] Painel: agendamentos, fila de atendimento e resposta manual
- [x] Chat web
- [x] WhatsApp, demonstrado no ambiente de testes da 360dialog
- [x] Evals com taxa de acerto publicada aqui
- [x] Limite de mensagens por visitante, por IP e no total do dia
- [x] Acompanhamento de tokens e tempo por resposta, sem o texto das conversas
- [ ] Deploy e landing page com demonstração

Fora do MVP: pagamentos, áudio, imagens, integração com Google Calendar, vários
clientes no mesmo deploy e WhatsApp com número verificado.

## Documentação

- [Escopo](docs/escopo.md)
- [Plano](docs/plano.md)
- [Acompanhar o bot no Logfire](docs/logfire.md)
- [Decisões de arquitetura](docs/adr/)
- [Progresso](docs/progresso.md)
