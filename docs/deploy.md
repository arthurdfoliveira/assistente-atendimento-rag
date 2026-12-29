# Colocar no ar, de graça

O site fica na Vercel, a API no Render, o banco no Neon e o contador de mensagens no Upstash.
Use só os planos gratuitos. **Se alguma tela exigir um cartão, pare**: ou o caminho está errado,
ou o plano mudou.

As chaves são coladas direto nos sites e no arquivo `.env.producao` da sua máquina, que o Git
ignora. Nunca em um commit, em um print ou no chat.

Faça na ordem: cada passo usa algo do anterior.

## 1. Neon (banco)

1. Abra https://neon.com e entre com o GitHub.
2. Crie um projeto: nome `atendimento`, a versão **17** do Postgres e a região **AWS US East 1
   (N. Virginia)**. A API vai ficar na mesma região, para as consultas serem rápidas.
3. Clique em **Connect** e copie o endereço, que começa com `postgresql://`. Mostre a senha
   antes de copiar, senão vão asteriscos no lugar dela.

Não precisa editar o endereço: a API entende o formato do Neon.

## 2. Carregar o negócio no banco novo

Na pasta do projeto, crie o arquivo:

```bash
nano .env.producao
```

Escreva uma linha só, com o seu endereço depois do `=`, sem espaços:

```
DATABASE_URL=postgresql://...
```

Salve com `Ctrl+O`, `Enter`, e saia com `Ctrl+X`. Com o Docker aberto, rode:

```bash
make seed ENV_FILE=.env.producao
```

Devem aparecer os documentos com `novo`. Depois crie o seu usuário do painel, com uma senha
que você não usa em outro lugar:

```bash
make usuario EMAIL=voce@exemplo.com ENV_FILE=.env.producao
```

## 3. Upstash (contador de mensagens)

1. Abra https://console.upstash.com e entre com o GitHub.
2. Em **Redis**, crie um banco: nome `atendimento`, região **us-east-1 (N. Virginia)**, plano
   **Free**.
3. Copie o endereço que começa com `rediss://`, com dois "s": é a conexão protegida. Ele fica
   na aba **TCP**. O endereço `https://`, da aba REST, não serve.

## 4. Render (API e bot)

1. Abra https://dashboard.render.com e entre com o GitHub.
2. Clique em **New** e depois em **Blueprint**. Escolha o repositório
   `assistente-atendimento-rag`. O Render lê o arquivo `render.yaml` e já sabe o que criar.
3. Ele pede os valores que não ficam no código:

   | Campo | De onde vem |
   | --- | --- |
   | `DATABASE_URL` | o endereço do Neon (passo 1) |
   | `REDIS_URL` | o endereço do Upstash (passo 3) |
   | `GEMINI_API_KEY` | o seu `.env` |
   | `GROQ_API_KEY` | o seu `.env` |
   | `LOGFIRE_TOKEN` | o seu `.env` |
   | `TELEGRAM_BOT_TOKEN` | o seu `.env` |
   | `TELEGRAM_WEBHOOK_SECRET` | o seu `.env` |

4. Confira se o plano mostrado é **Free** e confirme. A primeira vez leva uns 10 minutos.
5. Quando aparecer **Live**, copie o endereço, parecido com
   `https://assistente-atendimento-api.onrender.com`, e abra-o com `/health` no fim. Deve
   aparecer `"status":"ok"`.

Se o endereço tiver um final diferente, o de `apps/web/vercel.json` precisa ser trocado antes
do passo 5.

Nos próximos envios ao GitHub, o Render publica sozinho, e só depois que os testes passam.
Se ele não começar em alguns minutos, use **Manual Deploy > Deploy latest commit**.

## 5. Vercel (chat e painel)

1. Abra https://vercel.com e entre com o GitHub, no plano **Hobby**.
2. Clique em **Add New**, **Project**, e importe `assistente-atendimento-rag`.
3. Em **Root Directory**, clique em **Edit** e escolha `apps/web`. Sem isso, nada funciona.
4. Não há variáveis para preencher. Clique em **Deploy**.
5. Abra o endereço que ele der, com `/chat` no fim, e faça uma pergunta.

## 6. Visita automática (para a API não dormir)

O Render desliga a API depois de 15 minutos sem visitas, e ela leva uns 2 minutos para voltar.

1. Abra https://cron-job.org e crie uma conta.
2. Crie uma tarefa com o endereço da API terminado em `/health`, a cada **10 minutos**.
3. Ligue o aviso por e-mail em caso de falha: você fica sabendo se a API cair.

## 7. Telegram no servidor

Com a API no ar, o bot deixa de precisar do túnel e do seu computador. Este comando usa o seu
`.env` normal, que já tem a chave do bot:

```bash
make telegram-webhook URL=https://assistente-atendimento-api.onrender.com
```

A partir daí o Telegram fala só com o servidor. Para testar mudanças na sua máquina, use o
chat local ou `make conversa`.

## 8. Limite por IP

Entre o visitante e a API ficam a Vercel e o Render, e cada um anota de quem recebeu o pedido.
`TRUSTED_PROXIES` diz quantas dessas anotações, contando do fim, são confiáveis. Enquanto ela
não é preenchida, todos os visitantes dividem o mesmo limite por IP.

Medido em 2026-12-29: **4**, já configurado no `render.yaml`. Se a hospedagem mudar, meça de
novo:

1. Faça uma pergunta no chat do site.
2. No Render, em **Logs**, busque `Forwarded` e veja o N de `X-Forwarded-For com N endereço(s)`.
3. Troque o valor no `render.yaml` e envie ao GitHub.

Quem chama a API direto pelo endereço do Render, sem passar pelo site, consegue inventar o IP.
O limite total do dia continua valendo para essa pessoa.

## O que fica desligado

O WhatsApp: o número de testes tem poucos envios, guardados para a demonstração em vídeo.
