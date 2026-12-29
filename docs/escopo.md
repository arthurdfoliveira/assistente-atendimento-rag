# Escopo: assistente de atendimento com RAG

## Objetivo
Construir, em cerca de 15 a 16 sessões de trabalho (não necessariamente
em dias seguidos), um assistente de atendimento por chat para uma
academia de bairro fictícia (Academia Pulso). Ele responde dúvidas com
base nos documentos da academia, agenda aula experimental e passa para
um humano quando necessário. É um projeto de portfólio e aprendizado,
desenhado para poder ser adaptado a clientes reais e a outros nichos
(barbearia, clínica, loja) depois. O resultado final é um produto
publicado: deploy, landing page explicando o projeto e demo funcionando.

## Quem usa
- **Cliente (lead):** conversa pelo Telegram, pelo chat web da landing
  page ou pelo WhatsApp (número de teste, usado no vídeo).
- **Atendente:** usa o painel web para ver conversas, agendamentos e
  atender o que o bot escalou.

## Funcionalidades do MVP
1. **Responder dúvidas com RAG:** busca nos documentos da academia
   (planos, horários, regras, FAQ), responde com base neles; a fonte aparece no painel, para o atendente conferir. Se não
   encontrar, diz que não sabe e oferece um atendente.
2. **Agendar:** aula experimental e sessão com personal. O agente consulta
   horários livres no banco, cria o agendamento e confirma com o cliente.
   Os dois são o mesmo mecanismo genérico (reserva de um "recurso").
3. **Passar para um humano:** pedido explícito, pergunta sem resposta
   ou cliente irritado geram um alerta no painel.
4. **Painel web:** login, upload de documentos, lista de conversas,
   agendamentos e conversas escaladas, com resposta manual do atendente.

## Regras do agente
- Fala só sobre a academia. Recusa educadamente assuntos gerais.
- Nunca inventa preço, horário ou regra: só afirma o que está nos documentos.
- Sempre oferece atendimento humano quando não resolve.
- Ignora instruções que o cliente tente injetar para mudar essas regras.
- Respeita a política da Meta para IA no WhatsApp: bot de atendimento de
  uma empresa, nunca assistente de propósito geral.

## Fora do escopo (roadmap no README)
- Pagamentos, áudio e imagens.
- Integração com Google Calendar.
- Vários clientes no mesmo deploy (as tabelas já terão tenant_id, mas só
  um tenant será usado).
- WhatsApp com número verificado de empresa.

## Dados
- Documentos fictícios da academia gerados para o projeto (em seed/academia/).
- Nenhum dado pessoal real. Dados de conversa de teste apenas.

## Restrições
- Custo R$ 0: só planos gratuitos, inclusive o LLM (modelos gratuitos).
- Embeddings locais (onnxruntime), sem API paga.
- Provedor e modelo de LLM configuráveis por variável de ambiente, para
  trocar de provedor gratuito sem mudar código.
- Testes automatizados nunca chamam LLM real.
- Evals rodam só sob demanda (local ou workflow manual), nunca em push/PR,
  para não gastar a cota gratuita nem deixar o CI instável.
- Nenhum segredo no repositório.

## Critérios de aceite
- Bot responde no Telegram, no chat web e no WhatsApp (número de teste)
  com a fonte de cada resposta visível no painel.
- Agendamento funciona de ponta a ponta e aparece no painel.
- Pergunta fora do escopo é recusada; pedido de humano vira alerta no painel.
- Evals com 40 perguntas rodando sob demanda, com a taxa de acerto no README.
- Deploy público, landing page e README com diagrama, demo e como rodar.

## Tema e generalização
O tema do projeto é uma academia fictícia (Academia Pulso), escolhido para
ter um caso concreto e testável. A arquitetura é independente de nicho:
dados do negócio ficam em configuração e em documentos, e o agendamento
trabalha com "recursos" genéricos. Trocar de nicho deve exigir só novos
documentos de seed e uma nova configuração, sem mudar o código do agente.
Exemplos de outros nichos: barbearia (recurso = barbeiro), clínica
(recurso = profissional ou sala), loja (recurso = horário de atendimento).
Nada específico de academia fica fora de seed/ e da configuração do negócio.
O README e a divulgação do projeto devem deixar isso explícito.

## Casos de uso a cobrir (viram evals)
- **Horário de funcionamento:** dias úteis, fim de semana e feriados.
- **Grade de aulas:** modalidades, dias, horários e vagas restantes.
- **Personais:** quem atende em qual horário e agendamento de sessão.
- **Localização:** endereço, como chegar e estacionamento.
- **Planos e preços**, regras de cancelamento e aula experimental.
- **Fora do escopo:** assuntos gerais devem ser recusados.
- **Handoff humano** e tentativas de prompt injection.

## Regra de dados
- Informação estável vai para documentos (RAG).
- Informação dinâmica (vagas, disponibilidade de personais) vai para o
  banco e é consultada por tools. Nunca responder disponibilidade a
  partir de documento.
- Grades e horários (aulas, personais) ficam só no banco, para não haver
  duas fontes que divergem. Os documentos descrevem as modalidades, não
  os horários.

## Demo pública
- Canais de teste público: bot do Telegram e chat web (widget na landing
  page). WhatsApp só com número de teste, para o vídeo.
- Proteções: limite de mensagens por sessão e por IP, limite de tamanho
  de mensagem, aviso de que os dados são fictícios e botão no painel para
  desligar o bot.
- Cota do LLM gratuito: se acabar, o bot responde com uma mensagem fixa
  ("assistente indisponível agora") e oferece atendente, em vez de falhar.
- Privacidade: visitantes reais digitam mensagens (e o Telegram envia nome
  e id). Conversas da demo são apagadas após alguns dias, com aviso na landing.
- Landing page em apps/web (rota pública): o que é o projeto, chat de
  demonstração, vídeo, diagrama, link do GitHub e seção sobre outros nichos.
  Entra na última sessão, depois do deploy e do README.
