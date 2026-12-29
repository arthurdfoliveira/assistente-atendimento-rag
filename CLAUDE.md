# Assistente de atendimento com RAG

## Contexto
- Projeto de portfólio e aprendizado: explique o porquê das decisões.
- Escopo: docs/escopo.md (fonte de verdade). Plano: docs/plano.md (leia só a
  seção do dia). Progresso: docs/progresso.md. Decisões: docs/adr/.
- Ao fim de cada sessão, atualize docs/progresso.md.

## Comandos (criados no Dia 1)
- make dev    → sobe tudo via Docker Compose
- make test   → pytest (unit + integration; precisa do Docker aberto)
- make test-unit → só os unitários, sem Docker
- make migrate → aplica as migrations; make migration m="..." cria uma nova
- make seed   → carrega seed/academia no banco (NICHO=<pasta> para outro)
- make busca Q="..." → trechos encontrados; make eval-busca → mede a busca (sem LLM)
- make conversa → conversa com o bot no terminal (gasta a cota do LLM)
- make agendamentos → reservas confirmadas no banco
- make atendimentos → quem está esperando um atendente
- make usuario EMAIL=... → usuário do painel (http://localhost:5173/painel)
- make tipos  → gera os tipos do front; rode ao mudar rota ou schema da API
- make lint   → ruff + mypy (api), eslint + tsc (web)
- ENV_FILE=.env.producao antes de make seed/usuario → fala com o que está no ar (docs/deploy.md)
- make evals  → roda evals/ contra o agente (sob demanda, nunca no push); SALVAR=1 guarda a nota

## Arquitetura
- Camadas: routers → services → repositories. Router não faz SQL.
- Canais implementam channels/base.py. O chat do site (/chat) é público: a conversa é a do
  cookie do visitante, nunca de um id recebido. O agente não importa nada de channels/.
- Webhook só valida e enfileira; o worker processa e responde.
- O agente só acessa dados via tools, e app/agent/grounding.py confere fontes e números.
  Não afrouxe essa conferência para uma resposta passar.
- "Hoje" e "amanhã" são resolvidos e conferidos por app/agent/dates.py, não pelo modelo.
- Reserva e cancelamento: proposta em uma mensagem, confirmação em outra, garantidas
  por app/services/booking.py. O texto de "agendado" sai do sistema, nunca do LLM.
- A fonte da resposta vai em Message.sources e só aparece no painel, nunca para o cliente.
- Cor, logo, saudação e sugestões vêm do seed (`brand` no negocio.yaml e logo.svg). As telas
  usam os nomes de cor de apps/web/src/index.css (ground, surface, ink, accent...).
- Limite de mensagens em services/rate_limit.py, contado antes de chamar a IA.
- Acompanhamento só via core/telemetry.py. Texto de conversa, nome e telefone nunca vão
  para o Logfire nem para o log.
- Toda entrada/saída de API usa schema Pydantic.
- Rotas do painel ficam em /api, exigem login (UserDep) e filtram por user.tenant_id.
- Front em apps/web/src/features/<assunto>: telas, e queries.ts com as chamadas à API.

## Neutralidade de nicho
- Nada específico de academia fora de seed/ e da configuração do negócio.
- Código, prompts e modelos falam em "negócio", "recurso", "agendamento";
  nomes, horários, modalidades e tom vêm da configuração ou dos documentos.
- Checagem: `grep -riE "academia|pulso|muscula|personal" apps/api/app` deve vir vazio.

## Custo: R$ 0
- Só planos gratuitos. Não sugira serviço ou modelo pago.
- Embeddings locais (app/rag/embeddings.py, com onnxruntime). Provedor e modelo de LLM via variável de ambiente.
- Testes nunca chamam LLM real: use TestModel/FunctionModel do PydanticAI.
- Evals só sob demanda (make evals ou workflow manual), nunca em push/PR.

## Regras
- Commits sempre semânticos (Conventional Commits, em português):
  `tipo(escopo opcional): descrição`, com tipo feat, fix, docs, test, refactor,
  chore, ci ou build. Um assunto por commit.
- **Sem marca do Claude:** nunca adicionar `Co-Authored-By: Claude`, "Generated
  with Claude Code" ou qualquer outra marca de autoria do Claude/Anthropic em
  commits, PRs, issues, tags, releases, código ou documentos. O autor é só o Arthur.
- Nunca commitar .env nem chaves.
- Nunca editar migration já aplicada; crie outra.
- Toda feature nova vem com teste. Não desative testes para passar.
- Antes de implementar algo grande, proponha o plano e espere aprovação.
