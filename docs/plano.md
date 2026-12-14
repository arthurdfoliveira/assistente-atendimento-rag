# Plano do projeto: assistente de atendimento com IA

Dec 14, 2026 · @Arthur Oliveira

## Nome do projeto

"Atende.ai" era só um nome de trabalho e já existe no mercado, então o projeto ganha um nome próprio antes do primeiro commit. Use duas camadas: um nome de repositório descritivo, que o recrutador entende na hora, e uma marca curta para a demo e o LinkedIn.

- **Repositório:** `assistente-atendimento-rag` ou `whatsapp-rag-agent`.
- **Marca (sugestões):** Recado, Plantão, Balcony, Prontidão.
- **Antes de escolher:** pesquise o nome no GitHub, no Google e no Instagram. Se um dia for vender com essa marca, consulte também o INPI.

## Objetivo e escopo do MVP

Em até 3 semanas, entregar um assistente que atende clientes de uma academia de bairro pelo Telegram e pelo WhatsApp (número de teste), respondendo só com base nos documentos da academia. O nicho é fictício, mas os documentos devem parecer reais: tabela de planos, horários, regras e FAQ.

**Funcionalidades do MVP**

1. **Responder dúvidas com RAG:** busca nos documentos da empresa e cita a fonte. Se não achar, diz que não sabe em vez de inventar.
2. **Agendar aula experimental:** o agente consulta horários livres no banco e grava o agendamento, com confirmação.
3. **Passar para um humano:** pedido explícito, dúvida sem resposta ou cliente irritado geram um alerta no painel.
4. **Painel web:** login, upload de documentos, lista de conversas, agendamentos e conversas escaladas.

**Fora do MVP (vira roadmap no README)**

- Pagamentos, áudio e imagens.
- Integração com Google Calendar.
- Vários clientes no mesmo deploy. As tabelas já nascem com `tenant_id`, mas só um tenant é usado.
- WhatsApp com número verificado de empresa.

**Regra de escopo do agente:** ele só fala sobre a academia, recusa assuntos gerais e sempre oferece atendimento humano. Isso atende à política da Meta para IA no WhatsApp, que desde jan/2026 proíbe chatbots de propósito geral e permite bots de atendimento de uma empresa.

## O que você vai aprender de novo

O projeto foi desenhado para te levar além do que você já fez no Rocket Lab e na faculdade. Cada item abaixo vira uma linha de currículo ou uma resposta forte em entrevista.

| Tema | O que fazer no projeto | Por que importa em vaga |
| --- | --- | --- |
| RAG com pgvector | Chunking, embeddings, busca híbrida (vetor + texto) e citação da fonte | É o padrão de IA aplicada em empresa |
| Avaliação de agente (evals) | Conjunto de 40 perguntas com resposta esperada, rodando no CI | Diferencia quem testa IA de quem só faz demo |
| Webhooks | Validar assinatura, responder rápido, tratar mensagem duplicada (idempotência) | Toda integração real usa |
| Fila e tarefas em segundo plano | Redis + arq: o webhook enfileira e um worker processa | Padrão de sistemas que não podem travar |
| Docker Compose multi-serviço | API, worker, Postgres, Redis e front sobem com um comando | Pedido em quase toda vaga |
| Migrations | Alembic versionando o schema | Banco em produção não se altera na mão |
| Testes de integração | pytest + testcontainers com Postgres real | Mostra maturidade de engenharia |
| CI/CD | GitHub Actions: lint, testes, evals e deploy | Mostra que o projeto é mantido |
| Observabilidade | Traces das chamadas do agente com Logfire | Saber custo e latência por conversa |
| Segurança de LLM | Defesa contra prompt injection e limite de escopo | Assunto quente em entrevista |
| Auth no painel | Login com JWT e rotas protegidas no React | Base de qualquer SaaS |

## Stack e custos

O projeto inteiro roda de graça ou quase: o único gasto real é o LLM, na faixa de poucos dólares durante as 3 semanas se você usar um modelo barato. Os limites dos planos gratuitos são aproximados e mudam com frequência, então confira antes de escolher.

| Camada | Ferramenta | Custo aproximado |
| --- | --- | --- |
| API e agente | Python, FastAPI, PydanticAI | Grátis |
| LLM | Modelo barato via OpenRouter, com limite de gasto configurado | Poucos dólares no projeto todo |
| Embeddings | fastembed (roda local na CPU) ou um modelo de embedding barato via API | Grátis ou centavos |
| Banco | PostgreSQL + pgvector (Docker local; Neon ou Supabase em produção) | Plano gratuito |
| Fila | Redis + arq (Docker local; Upstash em produção) | Plano gratuito |
| Painel | React, TypeScript, Vite, Tailwind | Grátis |
| Hospedagem | Vercel (painel) e Render ou Koyeb (API e worker) | Plano gratuito; a API pode "dormir" e demorar no primeiro acesso |
| Canais | Bot do Telegram e número de teste da WhatsApp Cloud API | Grátis |
| Observabilidade | Logfire | Plano gratuito |
| CI | GitHub Actions | Grátis em repositório público |

Defina um limite de gasto no OpenRouter no primeiro dia. Um loop de testes chamando o LLM sem limite é o jeito mais rápido de perder dinheiro nesse projeto.

## Arquitetura

O webhook responde em milissegundos e só coloca a mensagem na fila; quem pensa é o worker. Isso evita que o Telegram ou a Meta reenviem a mensagem por demora, e permite trocar de canal sem tocar no agente.

*Diagram: O webhook só enfileira; o worker roda o agente e grava tudo no Postgres (arquitetura do assistente · 8 componentes)*

O agente nunca acessa o banco diretamente: tudo passa pelas tools, que são funções Python com testes próprios. O painel usa a mesma API, com rotas protegidas por login.

## Estrutura do repositório e CLAUDE.md

Um monorepo com a API e o painel separados, e a lógica do agente sem saber de qual canal a mensagem veio.

```
assistente-atendimento-rag/
├── CLAUDE.md
├── README.md
├── .gitignore
├── Makefile                 # make dev, make test, make lint, make evals
├── docker-compose.yml       # api, worker, postgres+pgvector, redis, web
├── .env.example
├── .github/workflows/ci.yml
├── docs/
│   ├── plano.md             # este plano, exportado em Markdown
│   ├── escopo.md            # escrito por você
│   ├── progresso.md         # diário atualizado ao fim de cada sessão
│   └── adr/                 # decisões de arquitetura numeradas
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── core/        # config, logging, segurança
│   │   │   ├── channels/    # base.py (interface), telegram.py, whatsapp.py
│   │   │   ├── agent/       # agente PydanticAI, prompts, tools
│   │   │   ├── rag/         # ingestão, chunking, embeddings, busca
│   │   │   ├── routers/     # webhooks, painel, auth
│   │   │   ├── services/    # regras de negócio
│   │   │   ├── repositories/
│   │   │   ├── models/      # SQLAlchemy
│   │   │   ├── schemas/     # Pydantic
│   │   │   └── worker.py    # tarefas do arq
│   │   ├── migrations/      # Alembic
│   │   └── tests/           # unit/ e integration/
│   └── web/                 # React + Vite + TS
├── evals/
│   ├── perguntas.yaml       # pergunta, resposta esperada, fonte
│   └── run_evals.py
└── seed/
    └── academia/            # documentos fictícios da academia
```

**Modelo de CLAUDE.md** (o Claude Code lê esse arquivo em toda sessão):

```markdown
# Assistente de atendimento com RAG

## Contexto
- Projeto de portfólio e aprendizado: explique o porquê das decisões.
- Plano: docs/plano.md (leia só a seção do dia em curso).
- Escopo: docs/escopo.md. Progresso: docs/progresso.md.
- Ao fim de cada sessão, atualize docs/progresso.md.

## Comandos
- make dev    → sobe tudo via Docker Compose
- make test   → pytest (unit + integration)
- make lint   → ruff + mypy (api), eslint + tsc (web)
- make evals  → roda evals/ contra o agente

## Arquitetura
- Camadas: routers → services → repositories. Router não faz SQL.
- Canais implementam channels/base.py. O agente não importa nada de channels/.
- Webhook só valida e enfileira; o worker processa e responde.
- Toda entrada e saída de API usa schema Pydantic.

## Regras
- Nunca commitar .env nem chaves.
- Nunca editar migration já aplicada; crie outra.
- Toda feature nova vem com teste. Não desative testes para passar.
- Testes não chamam LLM real: use o TestModel do PydanticAI.
- Antes de implementar algo grande, proponha o plano e espere aprovação.
```

## Cronograma de 3 semanas

São 15 dias de trabalho: a semana 1 entrega a base e o RAG, a semana 2 o agente e o painel, a semana 3 WhatsApp, qualidade e vitrine. Cada dia termina com commit e CI verde.

| Dia | Entrega | Tema novo |
| --- | --- | --- |
| 1 | Escopo, repositório, CLAUDE.md, esqueleto FastAPI + Docker Compose + CI, webhook do Telegram com eco | Docker Compose, CI |
| 2 | Modelos e migrations (tenants, documentos, chunks, conversas, mensagens, horários, agendamentos) | Alembic |
| 3 | Fila: webhook enfileira, worker responde; idempotência por id da mensagem | Redis + arq, webhooks |
| 4 | Ingestão: upload de PDF/Markdown, chunking, embeddings no pgvector | Embeddings, pgvector |
| 5 | Busca híbrida e testes de integração com Postgres real | testcontainers |
| 6 | Agente PydanticAI com tool de busca e resposta citando a fonte | RAG com agente |
| 7 | Tools de agendamento (listar horários, criar e confirmar) | Tool-calling com estado |
| 8 | Handoff humano, limite de escopo, defesa contra prompt injection | Segurança de LLM |
| 9 | Painel: login JWT, upload de documentos, lista de conversas | Auth fullstack |
| 10 | Painel: agendamentos, conversas escaladas, resposta manual do atendente | Fluxo humano + IA |
| 11 | Adaptador da WhatsApp Cloud API com número de teste | API da Meta |
| 12 | Evals: 40 perguntas, métrica de acerto, rodando no CI | Avaliação de LLM |
| 13 | Logfire: traces, custo e latência por conversa | Observabilidade |
| 14 | Deploy (Vercel + Render/Koyeb + Neon + Upstash) e teste ponta a ponta | Deploy multi-serviço |
| 15 | README, diagrama, vídeo de 60 s, post no LinkedIn | Comunicação técnica |

Se um dia estourar, corte do painel (dia 10) antes de cortar evals ou testes: são eles que diferenciam o projeto.

## Preparação antes do Dia 1

O projeto fica numa pasta do seu computador, e o Claude Code tira o contexto dos arquivos dessa pasta. Por isso este plano entra no repositório como `docs/plano.md`, e não como anexo no prompt. A preparação leva cerca de 1 hora.

### 1. Onde criar a pasta

- **Não use a Área de Trabalho.** Ela costuma ser sincronizada com OneDrive ou iCloud, o que atrapalha o Docker, o `node_modules` e o `.venv`.
- **Caminho sugerido:** `~/projetos/assistente-atendimento-rag`, sem espaços nem acentos.
- **No Windows:** use o WSL2 (Ubuntu) e crie a pasta dentro do Linux (`~/projetos`), não em `/mnt/c/...`, que é bem mais lento. Ligue a integração com WSL no Docker Desktop e abra a pasta no VS Code com a extensão WSL.
- **No Linux ou Mac:** use `~/projetos` direto.

### 2. Ferramentas

- [ ] Git com nome e e-mail configurados, e acesso ao GitHub (chave SSH ou `gh auth login`)
- [ ] Docker funcionando (`docker run hello-world`)
- [ ] Python 3.12 com `uv`, e Node 20 ou mais novo
- [ ] Claude Code instalado e logado, seguindo a documentação oficial
- [ ] Bot do Telegram criado no @BotFather, com o token guardado
- [ ] Conta no OpenRouter com limite de gasto configurado

### 3. Arquivos de contexto

Todo o contexto fica em Markdown dentro do repositório. O PDF é só para você ler.

| Arquivo | O que guarda | Quem escreve |
| --- | --- | --- |
| `CLAUDE.md` (raiz) | Regras permanentes, comandos e arquitetura. O Claude Code lê em toda sessão, então deve ser curto | Claude gera no Dia 1 a partir do modelo deste plano; você revisa |
| `docs/plano.md` | Este documento | Exportado daqui |
| `docs/escopo.md` | Nicho, funcionalidades e o que fica fora, em uma página | Você, à mão |
| `docs/progresso.md` | Diário do projeto: o que foi feito, decisões e pendências | Claude atualiza no fim de cada sessão; você revisa |
| `docs/adr/` | Decisões de arquitetura numeradas | Claude redige; você aprova |
| `seed/academia/` | Documentos fictícios da academia que o RAG vai ler | Claude gera no Dia 4; você revisa |

Não cole o plano inteiro no prompt nem importe ele dentro do `CLAUDE.md`. O `CLAUDE.md` só aponta para o plano, e o Claude lê a seção do dia quando precisar. Assim sobra espaço de contexto para o código.

### 4. Exportar este plano

1. Exporte este doc em Markdown.
2. Renomeie o arquivo para `plano.md` e coloque em `docs/`.
3. A partir daí, a versão oficial é o `docs/plano.md`. Se mudar algo no plano, edite esse arquivo.

Se o diagrama de arquitetura não vier na exportação, tudo bem: o texto em volta dele é suficiente.

### 5. Pasta, repositório e primeiro commit

```bash
mkdir -p ~/projetos/assistente-atendimento-rag/docs
cd ~/projetos/assistente-atendimento-rag
git init -b main
# copie plano.md para docs/ e escreva docs/escopo.md
printf ".env\n.venv/\nnode_modules/\n__pycache__/\n" > .gitignore
git add .
git commit -m "docs: plano e escopo do projeto"
gh repo create assistente-atendimento-rag --public --source=. --push
```

Sem o `gh`: crie no site do GitHub um repositório vazio (sem README) e siga os comandos que ele mostrar.

### 6. Prompt inicial

Abra o terminal na pasta e rode `claude`. Ligue o modo de planejamento (Shift+Tab), para ele propor sem editar arquivos, e envie:

```
Este é um projeto de portfólio que vou construir com você em 15 dias:
um assistente de atendimento com RAG para uma academia fictícia.

Contexto:
- docs/plano.md: plano completo (escopo, stack, arquitetura, cronograma).
- docs/escopo.md: escopo que eu escrevi.

Sobre mim: sou estudante de Ciência da Computação e quero aprender, não
só entregar. Já uso Python, FastAPI, PydanticAI, React e PostgreSQL.
Docker Compose, filas, pgvector, testcontainers e evals são novos para mim.

Tarefa de hoje (Dia 1), em etapas, esperando meu ok entre elas:
1. Leia os dois arquivos e aponte qualquer inconsistência no plano.
2. Crie o CLAUDE.md a partir do modelo da seção "Estrutura do
   repositório e CLAUDE.md" do plano.
3. Proponha a arquitetura e liste as decisões em aberto, com prós e
   contras. Não escreva código ainda.

Explique o porquê de cada decisão.
```

### 7. Como abrir e fechar as próximas sessões

Para abrir:

```
Leia CLAUDE.md e docs/progresso.md. Hoje é o Dia N do docs/plano.md:
<tema do dia>. Proponha o plano do dia antes de implementar.
```

Para fechar:

```
Atualize docs/progresso.md com o que fizemos, as decisões e as
pendências. Depois proponha a mensagem de commit.
```

Use `/clear` quando mudar de assunto na mesma sessão e Esc para interromper uma resposta que saiu do rumo.

## Dia 1 passo a passo

Ao fim do dia: repositório no GitHub, tudo subindo com `make dev`, CI verde e um bot do Telegram respondendo em eco. Conte com umas 5 a 6 horas.

1. **Preparação:** conclua a seção anterior, com pasta, ferramentas, `docs/plano.md`, `docs/escopo.md` e primeiro commit.
2. **Prompt inicial:** envie o prompt do item 6 da preparação. Revise o `CLAUDE.md` que ele criar e peça para salvar a arquitetura combinada como `docs/adr/001-arquitetura.md`.
3. **Esqueleto.** Prompt:

   > Crie o esqueleto do projeto conforme a estrutura do CLAUDE.md: FastAPI com /health, config via pydantic-settings lendo .env, docker-compose com api, postgres (imagem com pgvector) e redis, Makefile com dev/test/lint, ruff e mypy configurados, pytest com um teste de /health, e .env.example. Mostre o plano antes de criar os arquivos.
4. **CI.** Prompt:

   > Crie .github/workflows/ci.yml rodando lint e testes em push e pull request. Use cache de dependências.
5. **Primeira fatia vertical.** Prompt:

   > Crie a interface de canal em channels/base.py (receber mensagem, enviar resposta) e o adaptador do Telegram. Adicione POST /webhooks/telegram que valida o secret token do Telegram e responde em eco. Escreva primeiro o teste com um payload real de exemplo, depois a implementação.
6. **Testar de verdade:** exponha a API local com um túnel (ngrok ou cloudflared), registre o webhook no Telegram com `setWebhook` e mande uma mensagem para o bot.
7. **Fechar o dia:** use o prompt de fechamento da preparação para criar o `docs/progresso.md`. Revise o diff inteiro, faça o commit, confirme o CI verde e peça um README curto com objetivo, como rodar e roadmap.

Regra para todos os dias: leia cada diff antes de aceitar. Se não souber explicar uma linha, pergunte ao Claude por que ela existe antes de seguir.

## Definição de pronto

O projeto só entra no currículo e no LinkedIn quando todos os itens abaixo estiverem marcados.

**Produto**

- [ ] Bot responde no Telegram e no WhatsApp (número de teste) com citação da fonte
- [ ] Agendamento funciona de ponta a ponta e aparece no painel
- [ ] Pergunta fora do escopo é recusada; pedido de humano vira alerta no painel
- [ ] Deploy público funcionando, com usuário de demonstração para o painel

**Engenharia**

- [ ] `make dev` sobe tudo numa máquina limpa
- [ ] Testes unitários e de integração passando no CI
- [ ] Evals rodando no CI, com a taxa de acerto registrada no README
- [ ] Nenhum segredo no histórico do Git
- [ ] Pelo menos 3 ADRs em `docs/adr/`

**Vitrine**

- [ ] README com diagrama, GIF da demo, como rodar, resultados dos evals, custo por conversa e roadmap
- [ ] Vídeo de 60 segundos mostrando conversa no WhatsApp e painel ao mesmo tempo
- [ ] Post no LinkedIn com o problema, uma decisão técnica e o link do repositório
- [ ] Linha no currículo, no formato: "Assistente de atendimento com RAG e tool-calling (FastAPI, PydanticAI, pgvector, React), com fila assíncrona, X% de acerto em suíte de avaliação automatizada e deploy com CI/CD."
