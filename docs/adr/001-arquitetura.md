# ADR 001: Arquitetura do assistente

- **Status:** aceito
- **Data:** 2026-12-14

## Contexto

Assistente de atendimento com RAG para uma academia fictícia (Academia Pulso),
com arquitetura independente de nicho. As restrições que mais pesam
(docs/escopo.md):

- **Custo R$ 0**, inclusive o LLM. Nenhum cartão cadastrado em provedor.
- Canais: Telegram, WhatsApp (número de teste) e chat web na landing page.
- Trocar de nicho deve exigir só novo seed e nova configuração.
- Demo pública com proteções contra abuso.

Os limites dos planos gratuitos foram conferidos em 2026-12-14 e mudam com
frequência. Os números abaixo são o que se sabia nessa data e devem ser
revalidados no console de cada serviço quando a conta for criada.

## Visão geral

```
 Telegram / WhatsApp ──webhook──┐
                                ▼
 Navegador (chat web) ──POST──► API FastAPI ── valida, idempotência, rate limit
          ▲                     │                 └─ enfileira (TaskQueue)
          └──GET (polling)──────┤
                                ▼
                    Worker (processa a mensagem)
                                │
                     Agente PydanticAI (prompt montado da configuração)
                      ├─ buscar_documentos   → pgvector + FTS (RAG)
                      ├─ tools de agenda     → recursos/slots no banco
                      └─ escalar_para_humano
                                │
                    Postgres (dados, vetores, conversas)
                                │
 Painel React ◄── API (rotas protegidas) ── atendente responde pelo mesmo canal
```

Camadas: routers → services → repositories. O agente só acessa dados por tools.
O agente não importa nada de `channels/`.

## Decisões

### 1. LLM: cadeia de provedores gratuitos com `FallbackModel`

**Decisão:** o agente usa o `FallbackModel` do PydanticAI com uma lista de
modelos gratuitos lida de variável de ambiente, por exemplo
`LLM_MODELS=gemini-flash-lite,groq:…,openrouter:…:free`. Se um modelo responder
429 ou falhar, a chamada passa para o próximo. Quando todos falham, o bot
responde com uma mensagem fixa e oferece atendente.

**Por quê:** nenhuma cota gratuita isolada é suficiente. Em 2026-12:
- OpenRouter `:free`: 20 req/min e 50 req/dia sem crédito comprado.
- Gemini Flash: cerca de 20 req/dia.
- Gemini Flash-Lite: entre 500 e 1.000 req/dia (fontes secundárias).
- Groq: números conflitantes.

Um turno de agente faz de 2 a 3 chamadas. Encadear provedores soma as cotas
sem mudar código.

**Alternativas:** um provedor só, que é mais simples mas deixa a demo frágil;
um modelo local (Ollama), que tem custo zero mas não roda em hospedagem
gratuita.

**Consequências:** a qualidade varia com o modelo que respondeu. Por isso cada
resposta registra qual modelo a gerou (Logfire e tabela de mensagens). Os
modelos da cadeia precisam fazer tool-calling bem, o que os evals verificam.

**Revisão na sessão 6 (2026-12-24):**

- **Cadeia em uso:** `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` e, no Groq,
  `gpt-oss-120b` e `gpt-oss-20b`. Três modelos do Gemini caíam juntos, então a
  reserva precisa ser de outra empresa. O `gemini-3.8-flash` saiu: só 20 chamadas
  por dia. O Groq dá 100 chamadas por dia e 8.000 tokens por minuto em cada modelo,
  e cada resposta usa uns 4.000: serve de reserva, não de principal.
- **O plano gratuito fica sobrecarregado** (erros 503 e 429) por alguns segundos.
  Por isso, um modelo que falha é pulado por 60 s (`RestingModel`), e o agente
  tenta de novo uma vez antes da mensagem fixa.
  Se todos falharem, quem descansa por lentidão ou sobrecarga é acordado depois de
  5 s (`LastResort`); quem ficou sem cota (429) não. Antes disso, em 28/12, o bot
  desistiu de um agendamento sem consultar o Gemini, que só estava em descanso.
- **O código confere a resposta** (`app/agent/grounding.py`), em vez de confiar só
  nas instruções: informação do negócio exige fonte que veio da busca, e todo preço,
  horário, prazo ou porcentagem precisa aparecer no trecho citado. Se o modelo
  errar de novo depois de avisado, a resposta não é enviada.
- **O que isso não garante:** uma frase errada sem número passa. Os evals cobrem
  esse caso. O modelo não tem acesso à internet: a única ferramenta é a busca nos
  documentos do negócio.

### 2. Fila: interface `TaskQueue` com duas implementações

**Decisão:**
- **Local (Docker Compose):** arq + Redis, com o worker em container próprio.
- **Produção:** worker dentro do processo da API (tarefas asyncio iniciadas
  no lifespan do FastAPI).
- A implementação é escolhida por variável de ambiente
  (`QUEUE_BACKEND=arq|inprocess`).
- A idempotência fica no Postgres (`UNIQUE` em `messages` e a coluna
  `processed_at`), nas duas implementações.
- Em produção, o Redis (Upstash) serve só para rate limit.

**Por quê:** o Render não oferece background worker gratuito, e o arq consulta
o Redis em loop (a cada 0,5 s ≈ 5 milhões de comandos/mês), muito acima dos
500 mil comandos/mês do Upstash gratuito. Com a interface, o arq continua
sendo aprendido localmente e a produção fica em R$ 0.

**Alternativas:**
- arq em todo lugar: estoura a cota e não há worker gratuito.
- Fila no Postgres (`SKIP LOCKED`/procrastinate): durável e uma peça a menos,
  mas abre mão do aprendizado de Redis e arq e mantém o Neon sempre acordado.

**Consequências:** em produção, uma mensagem em processamento se perde se o
processo reiniciar. Isso é aceitável numa demo e fica documentado. A
idempotência (chave por id da mensagem do canal) vale nas duas
implementações. Os testes cobrem a interface com as duas implementações.

O arq está em modo de manutenção desde antes da adoção (última versão em abril
de 2026). Fica porque é pequeno, async e só roda localmente; o resto do código
conhece apenas `TaskQueue`, então trocá-lo mexe em `app/queue/arq.py` e no
worker.

### 3. Chat web: POST 202 + polling

**Decisão:** `POST /chat/messages` valida, enfileira e devolve 202 com o id da
conversa. O navegador faz `GET /chat/conversations/{id}/messages?after=…` a
cada ~1 s enquanto espera a resposta. O chat web é um canal como os outros
(`channels/web.py`).

**Por quê:** usa o mesmo caminho dos outros canais (fila → worker) e funciona
em qualquer hospedagem gratuita.

**Alternativas:** resposta síncrona, que cria um segundo caminho que pula a
fila e sofre timeout quando a API acorda devagar; SSE, que é visualmente
melhor mas exige pub/sub entre worker e API.

**Consequências:** um pequeno atraso e alguns requests a mais. SSE fica no
roadmap.

**Revisão na sessão 11:**

- **Rotas `POST /api/chat/messages` e `GET /api/chat`, sem id de conversa.** Quem é o
  visitante vem de um código aleatório em cookie HttpOnly, e o banco guarda só o hash.
  Com o id na URL, bastaria conhecê-lo para ler a conversa de outra pessoa.
- **A consulta devolve a conversa inteira** (até 100 mensagens), e não só as novas: é mais
  simples, e uma mensagem nunca se perde entre duas consultas.
- **Uma pergunta por vez:** o envio espera a resposta, para duas não saírem fora de ordem.
- **`Channel` só envia; `WebhookChannel` também confere a origem e lê o payload.** O chat
  não tem webhook. O `parse` devolve uma lista, porque a Meta junta mensagens num envio.

### 4. Embeddings: fastembed com `paraphrase-multilingual-MiniLM-L12-v2`

**Decisão:** modelo multilíngue de 384 dimensões, rodando local na CPU. A
busca é híbrida: pgvector (cosseno) e FTS do Postgres com a config
`portuguese`, combinados por RRF (Reciprocal Rank Fusion).

**Por quê:** o modelo padrão do fastembed é para inglês. Este está confirmado
no fastembed para Python e é leve o bastante para uma instância gratuita
(~512 MB de RAM), onde a API precisa gerar o embedding da pergunta.

**Alternativas:** `multilingual-e5-large`, de melhor qualidade mas com 1024
dimensões e ~2 GB, que não cabe na hospedagem gratuita; embeddings por API
paga, que violam o custo R$ 0.

**Consequências:** a dimensão 384 fica fixa na migration. Trocar por outro
modelo de 384 dimensões só exige rodar o seed de novo, porque o nome do modelo
faz parte da impressão digital de cada documento; outra dimensão exige também uma
migration.

**Revisão na sessão 14:** o modelo continua, mas roda direto no onnxruntime, sem o fastembed
(motivo na decisão 10).

**Revisão na sessão 4 (2026-12-23):** medimos antes de adotar.

| Modelo | Memória do processo | 1º lugar | Entre os 3 primeiros |
| --- | --- | --- | --- |
| MiniLM original | 676 MB | 15/20 | 18/20 |
| MiniLM compactado (int8) | 525 MB | 15/20 | 18/20 |
| multilingual-e5-small (int8) | 525 MB | 12/20 | 17/20 |

- Usamos a **versão compactada** (`Xenova/paraphrase-multilingual-MiniLM-L12-v2`,
  130 MB em disco): mesmo acerto, menos memória. A amostra é pequena.
- O modelo lê só **128 tokens** e ignora o resto sem avisar. A divisão em trechos
  respeita esse limite, medido com o tokenizador do próprio modelo.
- **Risco aberto:** nem a versão compactada cabe com folga em 512 MB junto com a
  API. Decidir antes da sessão 14 entre reduzir a memória e usar uma hospedagem
  gratuita com mais RAM. O código só conhece a interface `Embedder`.

**Busca, na sessão 5 (2026-12-23):**

- **RRF com peso 2 para o significado e 1 para as palavras,** 20 candidatos de
  cada lado e 8 trechos entregues ao agente. A busca por palavras ignora acentos
  (`unaccent`) e aceita qualquer palavra da pergunta, não todas.
- **Sem índice vetorial (HNSW).** Com menos de cem trechos, comparar com todos é
  instantâneo e exato; o HNSW é aproximado e só compensa com dezenas de milhares.
- **Sem corte por distância para o "não sei".** Perguntas sem resposta às vezes
  ficam mais perto dos documentos (0,34) do que perguntas com resposta (0,70). O
  agente decide lendo os trechos.
- **Dois conjuntos de medição** (`make eval-busca`): `perguntas.yaml`, usado para
  escolher os pesos, e `busca.yaml`, escrito depois, para não medir a busca com as
  perguntas que a calibraram.

### 5. Configuração do negócio: YAML no seed, carregado no banco

**Decisão:** `seed/<nicho>/negocio.yaml` guarda o nome do negócio, o tom, o
horário do atendimento humano, os tipos de recurso, os recursos e as regras de
horário recorrente. `make seed` valida o arquivo com um schema Pydantic e
carrega no banco (tabela `tenants`, coluna `config` JSONB, mais as tabelas de
recursos). Em runtime, a fonte é o banco.

**Por quê:** o arquivo é versionado no Git e fácil de comparar, e trocar de
nicho vira trocar a pasta. O banco permite edição futura pelo painel e o
multi-tenant do roadmap.

**Alternativas:** só YAML em runtime, que o painel não consegue editar; só o
banco, que fica sem histórico no Git e torna a troca de nicho opaca.

**Consequências:** o prompt do agente é um template preenchido pela
configuração. Nenhuma string de academia aparece em `apps/api/app`, e o `grep`
do CLAUDE.md verifica isso.

### 6. Agendamento: recursos genéricos com capacidade

**Decisão:** três tabelas:
- `resources` (tipo, nome, capacidade, details JSONB);
- `slots` (horários concretos de um recurso, gerados para as próximas semanas
  a partir das regras recorrentes da configuração);
- `bookings` (slot, cliente, status).

"Vagas restantes" = capacidade − reservas ativas.

**Por quê:** uma regra só atende aula experimental (capacidade 20), personal
(capacidade 1) e outros nichos, como barbeiro (capacidade 1). Disponibilidade
sempre vem do banco, como manda o escopo.

**Alternativas:** calcular horários livres na consulta, a partir das regras,
sem materializar slots: menos dados, mas consultas e testes mais complexos.

**Consequências:** é preciso um passo que gere os slots (no seed e,
periodicamente, por tarefa). A reserva usa transação com lock para não
estourar a capacidade.

**Revisão na sessão 7 (2026-12-24):**

- **Proposta e confirmação em mensagens diferentes** (tabela `booking_proposals`).
  O código recusa confirmar o que foi proposto na mesma mensagem, então o LLM não
  consegue reservar sozinho. A proposta vale 30 minutos e não segura a vaga.
- **O texto de "agendado" e "cancelado" é do sistema,** não do LLM. Uma resposta do
  modelo que afirme ter agendado é barrada.
- **Lotação com trava no horário** (`FOR UPDATE` em `slots`): a contagem de vagas e a
  reserva acontecem uma por vez em cada horário.
- **Slots para 14 dias,** recriados no início e a cada 6 h por uma tarefa no próprio
  processo, igual em desenvolvimento e em produção. Horário com reserva nunca é
  apagado.
- **Regras por tipo de recurso no `negocio.yaml`:** antecedência para agendar e
  cancelar, limite por cliente e datas fechadas.
- **O cliente é identificado pelo canal e pelo chat.** A mesma pessoa em dois canais
  conta como duas, e o limite por cliente vale em cada um.

### 7. Handoff humano

**Decisão:**
- A conversa tem os estados `bot`, `human` e `closed`.
- A tool `escalar_para_humano(motivo)` é usada nos três gatilhos (pedido
  explícito, pergunta sem resposta, cliente irritado). Ela muda o estado e
  gera o alerta no painel.
- Em `human`, o bot não responde. O atendente responde pelo painel, pelo
  mesmo canal do cliente, e devolve a conversa com "resolvido".
- Fora do horário de atendimento humano (vindo da configuração), o bot avisa
  quando haverá resposta.
- Na demo pública, a mensagem e a landing dizem que não há atendente real.

**Por quê:** evita bot e humano respondendo ao mesmo tempo, e não promete
resposta imediata quando ninguém está atendendo.

**Consequências:** detectar irritação depende do LLM, por isso os três
gatilhos entram nos evals.

**Revisão na sessão 8 (2026-12-24):**

- **Pergunta sem resposta gera uma oferta, não um repasse.** O bot pergunta se o
  cliente quer um atendente. Pedido explícito e irritação passam na hora.
- **O texto do repasse é do sistema,** com o próximo horário calculado a partir da
  configuração e das datas fechadas.
- **O cliente pode voltar ao bot** escrevendo "voltar". Sem isso, quem pedisse uma
  pessoa ficaria no silêncio até alguém resolver pelo painel (sessão 10).
- **"atendente" e "voltar" são comandos sem LLM:** funcionam com os modelos fora do ar.
- **Segurança em camadas, sempre no código:** número, vantagem ("grátis", "desconto")
  ou ação que a resposta afirme sem respaldo é barrada, assim como a cópia das
  instruções. A ideia é que, mesmo enganado, o modelo não tenha poder para causar
  estrago: ele não escolhe o cliente, o negócio nem o texto das ações.
- **Limite conhecido:** uma afirmação falsa sem número nem vantagem ainda passa.

**Revisão na sessão 10 (2026-12-28):**

- **Responder pelo painel assume a conversa,** mesmo sem pedido do cliente.
- **Atendente e bot disputam a mesma trava da conversa.** O painel desiste depois de
  3 s e pede para tentar de novo, porque o LLM pode segurá-la por dezenas de segundos.
- **A resposta é enviada pela própria API, sem fila:** o atendente precisa saber na hora
  se a mensagem chegou. Só é gravada se o canal aceitar.
- **Cada envio tem uma chave criada pela tela,** guardada em `external_id`: repetir não
  manda duas vezes.
- **Encerrar funciona mesmo se o aviso não for entregue.** Senão, quem bloqueasse o bot
  ficaria na fila para sempre.
- **Bot desligado avisa uma vez** e mantém o comando "atendente".

### 8. Web: um app Vite com rotas públicas e protegidas

**Decisão:**
- `apps/web` é um app só: a landing e o chat em `/`, o painel em `/painel`.
- No Vercel, um rewrite manda `/api/*` para a API. Para o navegador, tudo fica
  no mesmo domínio, então o JWT vai num cookie httpOnly, sem CORS e sem
  depender de cookie de terceiros.

**Por quê:** um deploy só. O cookie httpOnly é mais seguro que `localStorage`
contra XSS.

**Alternativas:** dois apps (landing e painel), com mais configuração e deploy;
JWT em `localStorage`, mais simples porém mais exposto.

**Consequências:** as rotas do painel precisam de guarda no front, e a API
valida o cookie em cada rota protegida.

**Revisão na sessão 16 (landing page):** a página apresenta o projeto, e não o negócio de
exemplo, então não usa a marca dele. O chat é o mesmo componente de `/chat`, sem iframe: a
política de segurança do site proíbe ser aberto dentro de outra página. Quem ainda não escreveu
não gera consultas repetidas à API.

**Revisão na sessão 9 (2026-12-28):**

- **Sem cadastro aberto:** o usuário nasce por comando (`make usuario`), com senha
  guardada em argon2.
- **Sessão de 8 h em cookie `httpOnly`, `SameSite=Lax`,** e o usuário é consultado a
  cada chamada: apagá-lo derruba a sessão na hora.
- **5 tentativas de login por e-mail a cada 15 min,** contadas no Redis. Se o Redis
  cair, o login fecha. O preço: quem souber o e-mail pode bloquear a conta por 15 min.
- **Documento enviado é processado pelo worker.** O modelo de embedding ocupa uns
  500 MB, e carregá-lo também na API dobraria a memória. A versão antiga continua
  valendo até a nova ficar pronta.
- **Tipos do front gerados do OpenAPI** (`make tipos`), e o CI falha se estiverem
  desatualizados.
- **TypeScript 5.9 e sem plugin de acessibilidade do ESLint:** o gerador de tipos e o
  `typescript-eslint` ainda não aceitam versões mais novas, e o plugin não suporta o
  ESLint 10.

### 9. Evals: sob demanda, com avaliação por regras

**Decisão:**
- Os evals rodam por `make evals` local e por um workflow manual
  (`workflow_dispatch`), nunca em push/PR.
- `evals/perguntas.yaml` traz a pergunta, a resposta esperada, a fonte
  esperada, a tool esperada e tags (para rodar subconjuntos).
- A nota vem primeiro de regras: citou a fonte certa, chamou a tool certa,
  recusou o que devia recusar. Só onde isso não basta entra um LLM como juiz.

**Por quê:** preserva a cota gratuita e dá resultados reproduzíveis. 40
perguntas × 2–3 chamadas cabem num dia de cota.

**Consequências:** a taxa de acerto e o modelo usado vão para o README a cada
rodada relevante.

**Revisão na sessão 12:**

- **Perguntas novas, à parte das conhecidas.** As 40 originais ajudaram a ajustar as
  instruções, então a nota delas mostra só se algo quebrou. As 20 de `novas.yaml` foram
  commitadas antes da primeira rodada, e a nota publicada é a dessa vez.
- **"Errou" e "a IA não respondeu" são contados separados.** Falta de cota não é erro do
  bot, mas esconder isso inflaria a nota.
- **Sem LLM como juiz.** As regras bastaram, junto com a leitura das respostas aprovadas,
  que achou dois deslizes que nenhuma regra pegava.
- **A tabela do README é gerada** de `evals/resultados/`, e um teste confere as duas.

### 10. Hospedagem gratuita

**Decisão:**
- **API e worker em processo:** web service gratuito do Render.
- **Banco:** Neon (pgvector incluído; a computação suspende e acorda na
  conexão).
- **Rate limit:** Upstash Redis.
- **Landing e painel:** Vercel.
- **Observabilidade:** Logfire (tokens e latência por conversa).

**Por quê:** todos têm plano gratuito sem cartão. O Supabase gratuito pausa o
projeto depois de uma semana sem uso, o que derrubaria a demo.

**Consequências:** a API dorme quando ociosa, e a primeira mensagem demora
para ser respondida (o Telegram reenvia, e a idempotência absorve isso). Os
limites devem ser reconferidos na sessão 14.

**Revisão na sessão 13 (limite e acompanhamento):**

- **Três limites, porque cada um cobre a falha do outro.** O do visitante some ao apagar o
  cookie; o do IP pega isso, mas um Wi-Fi é dividido por muita gente; o total do dia protege
  a cota mesmo contra muitos IPs.
- **Um script dentro do Redis** confere e conta de uma vez: duas mensagens simultâneas não
  passam juntas pela última vaga, e uma mensagem recusada não gasta o total de todos.
- **Sem Redis, o bot não chama a IA.** Sem contador, não haveria proteção.
- **O IP vira um código com segredo** e some em até um dia. Só vale o que os nossos
  servidores escreveram em `X-Forwarded-For` (`TRUSTED_PROXIES`): o resto o visitante inventa.
- **O código fala OpenTelemetry**, um padrão aberto, e só `core/telemetry.py` conhece o
  Logfire: trocar de ferramenta muda um arquivo.
- **O texto das conversas não é enviado.** Perde-se a leitura da conversa no Logfire, mas ela
  já está no painel, e dado pessoal não vai para um terceiro.

**Revisão na sessão 14 (deploy, 2026-12-29):**

- **O fastembed saiu; o modelo é o mesmo.** O processo ocupava 676 MB, e o plano gratuito do
  Render tem 512. Quase metade era a biblioteca que corta o texto em pedaços (288 MB). O
  sentencepiece faz o mesmo corte com 50 MB, e o total caiu para cerca de 360 MB. Um teste
  compara os dois cortes nos textos do projeto, e os trechos dos documentos não mudaram.
- **O modelo vai dentro da imagem.** O plano gratuito apaga o disco a cada partida.
- **A API atualiza o banco ao iniciar** (`MIGRATE_ON_START`), porque o plano gratuito não roda
  um comando antes do deploy. Serve para uma cópia da API; com duas, voltaria a ser um passo
  separado.
- **Simulado antes de publicar**, com 512 MB e 0,1 de CPU: 127 s para iniciar com o banco
  vazio, 372 MB depois de conversar, 377 MB lendo um documento de 110 KB.
- **O site chama a API pelo próprio domínio** (a Vercel repassa `/api`): o cookie continua
  sendo do mesmo site, e não é preciso liberar CORS.
- **Uma visita a cada 10 minutos mantém a API acordada.** Cabe nas 750 horas do mês. Ela vai
  em `/health`, que não toca no banco, para o Neon poder dormir. Se a API dormir mesmo
  assim, o chat explica a espera e abre sozinho.
- **Conversas somem 7 dias depois da última mensagem**, e a reserva, 7 dias depois do horário.
- **Koyeb descartado:** o plano gratuito dele não está mais disponível para contas novas.

**Revisão na sessão 14B (interface):**

- **A cara do negócio é configuração.** Cor, logo e frases vêm da pasta do seed, e a API
  recusa uma cor que não dê para ler sobre o fundo. Trocar de nicho troca o visual sem código.
- **A fonte saiu da mensagem do cliente.** No WhatsApp ninguém escreve "Fonte: ...". A
  conferência continua igual, e o trecho usado fica guardado para o atendente ver no painel.
  É uma cópia, porque o documento pode mudar depois.
- **A logo é mostrada como imagem**, e não como HTML: um script dentro do SVG não roda.
- **A fonte das letras é servida pelo próprio site**, sem chamar o Google a cada visita.

## Fixo, sem alternativa razoável

- `tenant_id` em todas as tabelas, com um tenant em uso.
- SQLAlchemy 2 async + asyncpg + Alembic.
- Testes nunca chamam LLM real (`TestModel`/`FunctionModel`). Testes de
  integração usam Postgres real via testcontainers.
- Documentos recuperados pelo RAG entram no prompt como dados delimitados,
  nunca como instruções. As tools só executam ações do escopo do negócio.
- Proteções da demo: rate limit por sessão e IP, limite de tamanho de
  mensagem, botão de desligar no painel e retenção curta das conversas da
  demo.

## Verificações pendentes

- Cotas atuais dos provedores de LLM: ao criar as contas.
- Nenhuma no momento.
