# Acompanhar o bot no Logfire

O Logfire mostra cada resposta por dentro: as buscas, o modelo que respondeu, os tokens e o
tempo de cada etapa. É opcional: sem a chave, nada é enviado e o projeto funciona igual.

**Custo:** o plano Personal é gratuito, não pede cartão e pausa ao chegar no limite do mês,
em vez de cobrar.

**Privacidade:** o texto das mensagens e das respostas, nomes e telefones não são enviados.
Vão só as etapas, os números e o id interno da conversa. O teste `test_telemetry.py` confere.

## Ligar

1. Crie a conta em <https://logfire.pydantic.dev> e um projeto, por exemplo `atendimento`.
2. No guia inicial, escolha **Observe Applications and Agents**, **Set it up myself** e
   **Python**. Não rode os comandos da tela: o código já está pronto. Abra a linha
   "Deploying to production or running in CI?" e copie só a chave, sem o `export`.
3. No `.env`, preencha `LOGFIRE_TOKEN=` com a chave, sem aspas. Nunca a cole em outro lugar.
4. Rode `docker compose up -d`, que recria os serviços com a chave nova.
5. Mande uma mensagem ao bot e abra a tela **Live** do projeto.

## O que olhar

Cada mensagem respondida vira uma linha `mensagem`. Dentro dela ficam as chamadas ao modelo,
as buscas e o envio. Os campos dela:

| Campo | O que é |
| --- | --- |
| `canal`, `conversa` | De onde veio e o id interno da conversa |
| `resposta`, `modelo` | Tipo da resposta e quem respondeu |
| `chamadas`, `tokens_entrada`, `tokens_saida` | O gasto da cota |
| `segundos` | Quanto o cliente esperou, com a fila |
| `limite` | Preenchido quando a mensagem passou do limite |
| `barrada` | Preenchido quando a conferência recusou a resposta |

As linhas `resposta refeita: ...` e `modelo falhou: ...` mostram por que uma resposta demorou.

## Consultas prontas

Na tela **Explore**, em SQL. Gasto e tempo por conversa:

```sql
SELECT attributes->>'conversa' AS conversa,
       count(*) AS mensagens,
       sum((attributes->>'tokens_entrada')::int + (attributes->>'tokens_saida')::int) AS tokens,
       avg((attributes->>'segundos')::float) AS espera_media
FROM records
WHERE span_name = 'mensagem'
GROUP BY conversa
ORDER BY tokens DESC
```

O que mais faz o bot refazer respostas:

```sql
SELECT span_name, count(*) AS vezes
FROM records
WHERE span_name LIKE 'resposta refeita%'
GROUP BY span_name
ORDER BY vezes DESC
```
