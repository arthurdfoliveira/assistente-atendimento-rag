# Escopo: assistente de atendimento com RAG

## Objetivo
Construir, em 15 dias, um assistente de atendimento por chat para uma
academia de bairro fictícia (Academia Pulso). Ele responde dúvidas com
base nos documentos da academia, agenda aula experimental e passa para
um humano quando necessário. É um projeto de portfólio e aprendizado,
desenhado para poder ser adaptado a clientes reais depois.

## Quem usa
- **Cliente (lead):** conversa pelo Telegram ou WhatsApp (número de teste).
- **Atendente:** usa o painel web para ver conversas, agendamentos e
  atender o que o bot escalou.

## Funcionalidades do MVP
1. **Responder dúvidas com RAG:** busca nos documentos da academia
   (planos, horários, regras, FAQ), responde citando a fonte. Se não
   encontrar, diz que não sabe e oferece um atendente.
2. **Agendar aula experimental:** o agente consulta horários livres no
   banco, cria o agendamento e confirma com o cliente.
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
- Custo próximo de zero: serviços gratuitos, exceto o LLM (modelo barato,
  com limite de gasto configurado).
- Testes automatizados nunca chamam LLM real.
- Nenhum segredo no repositório.

## Critérios de aceite
- Bot responde no Telegram e no WhatsApp (número de teste) com citação da fonte.
- Agendamento funciona de ponta a ponta e aparece no painel.
- Pergunta fora do escopo é recusada; pedido de humano vira alerta no painel.
- Evals com 40 perguntas rodando no CI, com a taxa de acerto no README.
- Deploy público e README com diagrama, demo e como rodar.
