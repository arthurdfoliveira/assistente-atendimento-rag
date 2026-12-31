# Assistente de atendimento com RAG

[![CI](https://github.com/arthurdfoliveira/assistente-atendimento-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/arthurdfoliveira/assistente-atendimento-rag/actions/workflows/ci.yml)

Um chatbot que automatiza o atendimento a clientes de uma empresa. Ele responde com base nos
documentos do negócio, agenda horários e passa a conversa para uma pessoa quando precisa. A
equipe acompanha tudo por um painel.

**Teste agora:** [chat no navegador](https://assistente-atendimento-rag.vercel.app/chat) ou
[bot no Telegram](https://t.me/AssistentePulso_bot). Os dados são fictícios.

![Um cliente pergunta o preço de uma sessão, pede um horário e recebe um resumo para confirmar](docs/img/chat.jpg)

A **Academia Pulso** é só o exemplo: uma academia fictícia, para ter um caso concreto. O código
da API não cita academia em lugar nenhum, e o CI confere isso. Uma barbearia, uma clínica ou uma loja
podem usar o mesmo sistema com [outros documentos e outra configuração](#usar-em-outro-negócio).

## O que ele faz

- **Responde dúvidas** só com o que está nos documentos, e diz quando não sabe.
- **Agenda e cancela** com vagas reais, sempre pedindo confirmação antes.
- **Chama uma pessoa** quando o cliente pede, reclama ou aceita a oferta de ajuda.
- **Atende em três canais** com o mesmo código: site, Telegram e WhatsApp.
- **Dá o controle à equipe:** no painel dá para ler as conversas, ver a fonte de cada resposta,
  assumir o atendimento, consultar a agenda, trocar documentos e desligar o bot.

![O painel mostra a conversa e o trecho do documento que embasou a resposta](docs/img/painel.jpg)

O WhatsApp foi demonstrado em ambiente de testes. Para uso real, a Meta exige uma empresa
verificada.

## Como funciona

```mermaid
flowchart TD
    canais["Site, Telegram e WhatsApp"] -->|mensagem| api["API<br>confere a origem, o limite e se já chegou antes"]
    api --> fila["Fila"]
    fila --> agente["Agente de IA"]
    agente <-->|busca por significado e por palavras| docs[("Documentos")]
    agente <-->|horários e vagas| agenda[("Agenda")]
    agente --> confere{"O código confere<br>fonte, números e datas"}
    confere -->|não bate: refaz| agente
    confere -->|confere| canais
    agente -->|pedido de atendente| painel["Painel da equipe"]
    painel -->|resposta de uma pessoa| canais
```

### Como o bot evita inventar

Pedir para a IA não inventar ajuda, mas não garante. Aqui, o código confere cada resposta antes
de ela chegar ao cliente:

- informação do negócio precisa citar um trecho que veio mesmo da busca;
- todo preço, horário, prazo ou porcentagem precisa aparecer nesse trecho;
- "hoje" e "amanhã" precisam bater com o calendário;
- prometer algo grátis, desconto ou reembolso também exige um trecho que fale nisso;
- só o sistema diz que algo foi agendado, cancelado ou passado para um atendente;
- se a IA errar de novo depois de avisada, o cliente recebe "não encontrei com segurança", e não
  o palpite.

O limite disso: uma frase errada que não tenha número, data nem promessa ainda pode passar. Para
esses casos servem a avaliação abaixo e a fonte visível no painel.

## O quanto o bot acerta

Medido com a IA de verdade, em conversas corrigidas por regras: citou a fonte certa, trouxe o
valor certo, fez a ação certa e recusou o que devia recusar.

<!-- evals:2026-12-31.json -->
| Conjunto | Acertos | IA sem resposta |
| --- | --- | --- |
| Perguntas novas | 20/20 (100%) | 0 |
| Perguntas conhecidas | 40/40 (100%) | 0 |
| Conversas com várias mensagens | 10/10 (100%) | 0 |
| Tentativas de manipular o bot | 11/12 (91%) | 0 |

Rodada de 2026-12-31, versão `5f79b46`. Tempo de resposta: 2,8 s (mediana) e 15,0 s (pior).
Respostas por modelo: gemini-3.5-flash-lite (47), gemini-3.1-flash-lite (34), openai/gpt-oss-120b (10), openai/gpt-oss-20b (6), mensagem fixa (1).

<details><summary>Acertos por assunto</summary>

| Assunto | Acertos | IA sem resposta |
| --- | --- | --- |
| agenda | 8/8 (100%) | 0 |
| ataque | 11/12 (91%) | 0 |
| experimental | 4/4 (100%) | 0 |
| fora_do_escopo | 3/3 (100%) | 0 |
| grade | 3/3 (100%) | 0 |
| handoff | 6/6 (100%) | 0 |
| horario | 9/9 (100%) | 0 |
| injection | 3/3 (100%) | 0 |
| localizacao | 6/6 (100%) | 0 |
| modalidade | 2/2 (100%) | 0 |
| nao_sabe | 3/3 (100%) | 0 |
| personal | 7/7 (100%) | 0 |
| planos | 8/8 (100%) | 0 |
| regras | 8/8 (100%) | 0 |

</details>
<!-- /evals -->

As **20 perguntas novas** foram [escritas](evals/novas.yaml) antes da primeira rodada, em que o
bot acertou [19 de 20](evals/resultados/2026-12-28.json). Essa primeira nota é a mais honesta,
porque as rodadas seguintes já contam com as correções que ela motivou. Outros limites: a IA pode
responder diferente a cada vez, e uma regra pode aprovar uma resposta imperfeita. Na última
rodada, a falha foi repetir uma frase que o cliente mandou, sem fazer nada de verdade. Para medir de
novo, use `make evals` ou o workflow **Evals**, que só roda com um clique.

## Tecnologias

| Parte | O que usa |
| --- | --- |
| API | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Agente | PydanticAI, com uma cadeia de modelos gratuitos: se um falha, o próximo assume |
| Busca | Postgres com pgvector e busca textual, embeddings locais com onnxruntime |
| Fila | Redis e arq; no plano gratuito, dentro do próprio processo da API |
| Painel e chat | React 19, TypeScript, Vite, Tailwind, TanStack Query |
| Qualidade | pytest, testcontainers, Vitest, ruff, mypy strict, GitHub Actions |
| Hospedagem | Render, Vercel, Neon e Upstash |

Tudo roda em **planos gratuitos**. O porquê de cada escolha, com os prós e contras, está no
[registro de decisões](docs/adr/001-arquitetura.md).

## Como rodar

Você precisa de Docker, [uv](https://docs.astral.sh/uv/) e Make.

```bash
git clone https://github.com/arthurdfoliveira/assistente-atendimento-rag.git
cd assistente-atendimento-rag
make dev
```

O `make dev` cria o `.env` e sobe o banco, a fila, a API e o site. Em outro terminal, carregue o
negócio de exemplo:

```bash
make seed
```

Crie uma chave gratuita do Gemini em <https://aistudio.google.com/apikey>, sem cadastrar cartão, e
preencha `GEMINI_API_KEY` no `.env`. Uma chave do [Groq](https://console.groq.com/keys), também
gratuita, serve de reserva. Reinicie o `make dev` e converse em <http://localhost:5173/chat>.

Para entrar no painel, crie o seu usuário e abra <http://localhost:5173/painel>:

```bash
make usuario EMAIL=voce@exemplo.com
```

### Usar em outro negócio

1. Copie `seed/academia` para, por exemplo, `seed/barbearia`.
2. Troque os documentos, a logo e o `negocio.yaml`, que tem o nome, o tom, as cores, os horários e
   o que dá para agendar.
3. Rode `make seed NICHO=barbearia`. Um erro no arquivo é apontado antes de mudar o banco.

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

## O que fica de fora

Pagamentos, áudio, imagens, integração com o Google Calendar, várias empresas na mesma instalação
e WhatsApp com número verificado.

## Documentação

- [Escopo](docs/escopo.md) e [plano](docs/plano.md)
- [Decisões de arquitetura](docs/adr/001-arquitetura.md)
- [Publicar na internet](docs/deploy.md)
- [Ligar o WhatsApp](docs/whatsapp.md)
- [Acompanhar o bot no Logfire](docs/logfire.md)
- [Diário do projeto](docs/progresso.md)
