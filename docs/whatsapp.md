# Ligar o WhatsApp

Há dois caminhos, e o código atende aos dois:

| | Ambiente de testes da 360dialog | Número da Meta |
|---|---|---|
| Exige empresa verificada | Não | Pode exigir, e bloqueia o envio até lá |
| Quem conversa com o bot | Só o celular que pediu a chave | Até 5 no teste; qualquer um com número próprio |
| Limite | 25 envios no total | 1.000 respostas grátis por mês |
| Para quê | Testar e gravar o vídeo | Um negócio real |

# Ambiente de testes da 360dialog

A [360dialog](https://docs.360dialog.com/docs/get-started/sandbox) é uma parceira da Meta.
Não pede cartão. O seu WhatsApp continua pessoal: você conversa com o número deles como
cliente, e eles recebem o seu número e as mensagens do teste.

1. No celular, abra <https://wa.me/551146733492?text=START> e envie `START`, em maiúsculas.
2. A resposta traz a chave (API key). Coloque no `.env`, sem aspas e sem espaços:

   ```
   WHATSAPP_SANDBOX_KEY=
   ```

3. Pare o `make dev` com Ctrl+C e rode de novo.
4. Em outro terminal, abra o túnel e copie a URL:

   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```

5. Em um terceiro terminal, na pasta do projeto, registre o endereço:

   ```bash
   make whatsapp-sandbox URL=https://SUA-URL.trycloudflare.com
   ```

6. O comando espera o túnel ficar no ar, o que pode levar minutos. Quando aparecer
   `Pode mandar a mensagem`, mande uma pergunta para o mesmo número.

**Cada resposta do bot gasta um dos 25 envios, que não se renovam.** Confira o texto das
respostas antes, no chat do navegador. A URL do túnel muda quando ele reinicia, e aí o
passo 5 precisa ser refeito.

Se a chave vazar, mande `NEW KEY` para o mesmo número, troque no `.env` e refaça os passos
3 e 5.

| Sintoma no log do worker | Causa |
|---|---|
| `chave inválida` | `WHATSAPP_SANDBOX_KEY` errada ou trocada |
| `este não é o celular que pediu a chave` | O número recebido difere do cadastrado: pode ser o nono dígito |
| `acabaram os 25 envios de teste` | Fim do limite |

Depois de uma dessas recusas, o canal para de enviar até o `make dev` ser reiniciado, para
não gastar o limite à toa.

# Número da Meta

O número de teste da Meta é gratuito e só envia para até 5 celulares cadastrados por você.
Os nomes das telas são os da documentação da Meta em dezembro de 2026 e podem mudar.

> **Não cadastre forma de pagamento.** São 1.000 respostas grátis por mês. Sem cartão, a Meta
> para de entregar quando elas acabam, em vez de cobrar
> ([preços](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)).
> Se alguma tela exigir cartão, pare: o projeto funciona sem o WhatsApp.

Você precisa de uma conta do Facebook e de um celular com WhatsApp.

## 1. Criar o app

1. Entre em <https://developers.facebook.com>, clique em **Login** e use a sua conta do
   Facebook. No primeiro acesso, clique em **Get Started** (ou **Começar**) e conclua o
   registro de desenvolvedor. Só depois abra <https://developers.facebook.com/apps>: sem
   login, esse endereço mostra "O link que você clicou é inválido".
2. Clique em **Create App** e preencha nome e e-mail.
3. Escolha **Connect with customers through WhatsApp**.
4. Selecione um portfólio de negócios ou crie um. Verificar a empresa não é necessário.
5. Confirme em **Create app**.

## 2. Pegar o número de teste

1. Clique em **Start using the API**, que abre a tela **API Setup**.
2. Conecte ou crie a conta do WhatsApp que a tela pedir.
3. Em **From**, deixe o número de teste e copie o **Phone number ID**. Não é o telefone.
4. Em **To**, cadastre o seu celular e confirme o código que chegar no WhatsApp.
5. Clique em **Generate access token** e copie. Esse token vence rápido: serve para o
   primeiro teste (veja o passo 6).
6. Clique em **Send message**. A mensagem de exemplo deve chegar no seu celular.

## 3. Pegar a chave secreta do app

No menu do app, em **App settings > Basic**, clique em **Show** ao lado de **App secret**.

## 4. Preencher o `.env`

Crie a senha do webhook:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Preencha as quatro linhas, sem aspas e sem espaços:

```
WHATSAPP_ACCESS_TOKEN=     (passo 2, item 5)
WHATSAPP_PHONE_NUMBER_ID=  (passo 2, item 3)
WHATSAPP_APP_SECRET=       (passo 3)
WHATSAPP_VERIFY_TOKEN=     (a senha que você acabou de criar)
```

Pare o `make dev` com Ctrl+C e rode de novo, para os containers lerem o `.env`.

## 5. Cadastrar o webhook

1. Em outro terminal, abra o túnel e copie a URL:

   ```bash
   cloudflared tunnel --url http://localhost:8000
   ```

2. No app da Meta, abra **Use cases > Customize > Configuration**.
3. Em **Callback URL**, cole a URL do túnel seguida de `/webhooks/whatsapp`.
4. Em **Verify token**, cole o `WHATSAPP_VERIFY_TOKEN` e salve. Túnel novo leva alguns
   minutos para ser encontrado: se falhar, espere e salve de novo.
5. Na lista de campos, assine **messages**. Sem isso, nada chega.
6. Mande "oi" do seu celular para o número de teste.

A URL do túnel muda quando ele reinicia, e aí o item 3 precisa ser refeito.

## 6. Token que dura mais

Em <https://business.facebook.com/latest/settings>, em **System users**, crie um usuário do
sistema, dê a ele acesso ao app e à conta do WhatsApp e gere um token de 60 dias com as
permissões `business_management`, `whatsapp_business_messaging` e
`whatsapp_business_management`. Troque no `.env` e reinicie o `make dev`.

## Se algo der errado

Os erros de envio aparecem no log do worker, com o código da Meta.

| Sintoma | Causa provável |
|---|---|
| `Canal whatsapp não configurado` | Falta uma das quatro linhas no `.env`, ou o `make dev` não foi reiniciado |
| A Meta recusa salvar o webhook | Túnel fechado, URL sem `/webhooks/whatsapp` ou senha diferente |
| `POST /webhooks/whatsapp` com 401 | `WHATSAPP_APP_SECRET` errado |
| `código 190` | Token vencido: gere outro |
| `código 131030` | O celular não está na lista de teste. No Brasil, confira também o nono dígito |
| `código 131031` | A Meta bloqueou a conta de teste. Peça a revisão em <https://business.facebook.com/business-support-home>; não crie outra conta nem use o seu número pessoal |
| Nada chega na API | Faltou assinar o campo **messages** |
