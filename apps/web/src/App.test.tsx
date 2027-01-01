import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "./api/client";
import { App } from "./App";
import { createQueryClient } from "./queryClient";
import { CONVERSATION, fail, makeDocument, server, USER } from "./test/server";

afterEach(() => vi.restoreAllMocks());

function open(path: string) {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

const loggedOut = http.get("*/api/auth/me", () => fail(401, "Faça login"));

// --- sessão ---

test("sem sessão mostra o login, e entrar abre as conversas", async () => {
  server.use(
    loggedOut,
    http.post("*/api/auth/login", async ({ request }) => {
      expect(await request.json()).toEqual({ email: "ana@teste.com", password: "senha" });
      return HttpResponse.json(USER);
    }),
  );
  const user = open("/painel/documentos");

  await user.type(await screen.findByLabelText("E-mail"), "ana@teste.com");
  await user.type(screen.getByLabelText("Senha"), "senha");
  await user.click(screen.getByRole("button", { name: "Entrar" }));

  // Volta para a página que a pessoa queria abrir
  expect(await screen.findByRole("heading", { name: "Documentos" })).toBeVisible();
  expect(screen.getByText("Negócio Teste")).toBeVisible();
});

test("login recusado mostra o motivo que veio da API", async () => {
  server.use(
    loggedOut,
    http.post("*/api/auth/login", () => fail(429, "Muitas tentativas. Tente de novo em 15 min.")),
  );
  const user = open("/painel");

  await user.type(await screen.findByLabelText("E-mail"), "ana@teste.com");
  await user.type(screen.getByLabelText("Senha"), "errada");
  await user.click(screen.getByRole("button", { name: "Entrar" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Muitas tentativas");
});

test("sessão vencida no meio do uso volta para o login", async () => {
  server.use(http.get("*/api/conversations", () => fail(401, "Faça login")));
  open("/painel/conversas");

  expect(await screen.findByLabelText("Senha")).toBeVisible();
});

test("sair volta para o login", async () => {
  server.use(http.post("*/api/auth/logout", () => new HttpResponse(null, { status: 204 })));
  const user = open("/painel/conversas");

  await user.click(await screen.findByRole("button", { name: "Sair" }));

  expect(await screen.findByLabelText("Senha")).toBeVisible();
});

// --- início ---

test("o início mostra quem espera, a agenda e o resumo do dia", async () => {
  server.use(
    http.get("*/api/overview", () =>
      HttpResponse.json({
        conversations: 4,
        handed_off: 1,
        channels: [
          { channel: "whatsapp", conversations: 3 },
          { channel: "web", conversations: 1 },
        ],
      }),
    ),
    http.get("*/api/attendance", () => HttpResponse.json([QUEUED])),
  );
  open("/painel");

  expect(await screen.findByRole("heading", { name: "1 pessoa esperando você" })).toBeVisible();
  expect(screen.getByRole("link", { name: /Maria/ })).toHaveTextContent("Cliente irritado");
  expect(await screen.findByText(/WhatsApp: 3, Chat do site: 1/)).toBeVisible();
  expect(await screen.findByText("Nenhuma reserva")).toBeVisible();
});

// --- conversas ---

test("lista vazia explica o que vai aparecer", async () => {
  open("/painel/conversas");

  expect(await screen.findByText("Nenhuma conversa ainda")).toBeVisible();
});

test("abre uma conversa e mostra o texto do cliente sem interpretar HTML", async () => {
  const attack = "<img src=x onerror=alert(1)>";
  server.use(
    http.get("*/api/conversations", () =>
      HttpResponse.json({ items: [CONVERSATION], has_more: false }),
    ),
    http.get("*/api/conversations/c1", () =>
      HttpResponse.json({
        ...CONVERSATION,
        messages: [
          {
            id: "1",
            role: "customer",
            content: attack,
            model: null,
            sources: null,
            created_at: "2027-01-04T12:00:00Z",
          },
          {
            id: "2",
            role: "bot",
            content: "Olá!",
            model: "modelo-x",
            sources: [{ title: "Preços", content: "Corte: R$ 40" }],
            created_at: "2027-01-04T12:00:01Z",
          },
        ],
      }),
    ),
  );
  const user = open("/painel/conversas");

  await user.click(await screen.findByRole("link", { name: /Maria/ }));

  const thread = await screen.findByRole("region", { name: "Conversa" });
  expect(await within(thread).findByText(attack)).toBeVisible();
  expect(within(thread).queryByRole("img")).toBeNull();
  expect(within(thread).getByText(/modelo-x/)).toBeVisible();
  expect(within(thread).getByText("Corte: R$ 40")).not.toBeVisible();
  await user.click(within(thread).getByText("Fonte: Preços"));
  expect(within(thread).getByText("Corte: R$ 40")).toBeVisible();
});

test("o filtro pede só quem está com atendente", async () => {
  server.use(
    http.get("*/api/conversations", ({ request }) => {
      const waiting = new URL(request.url).searchParams.get("status") === "human";
      return HttpResponse.json({ items: waiting ? [CONVERSATION] : [], has_more: false });
    }),
  );
  const user = open("/painel/conversas");
  await screen.findByText("Nenhuma conversa ainda");

  await user.click(screen.getByRole("button", { name: "Com atendente" }));

  expect(await screen.findByRole("link", { name: /Maria/ })).toBeVisible();
});

// --- atendimento ---

const QUEUED = {
  conversation_id: "c1",
  channel: "telegram",
  customer_name: "Maria",
  reason: "upset",
  waiting_since: new Date(Date.now() - 5 * 60_000).toISOString(),
  last_message: "que absurdo",
} satisfies Schemas["QueueItem"];

/** Uma conversa que muda de verdade quando o atendente age. */
function liveConversation(status: Schemas["ConversationStatus"]) {
  const state = { ...CONVERSATION, status, messages: [] as Schemas["MessageItem"][] };
  server.use(http.get("*/api/conversations/c1", () => HttpResponse.json(state)));
  return state;
}

test("a fila mostra motivo e espera, e o menu conta só quem espera", async () => {
  server.use(
    http.get("*/api/attendance", () =>
      HttpResponse.json([
        QUEUED,
        { ...QUEUED, conversation_id: "c2", customer_name: "José", waiting_since: null },
      ]),
    ),
  );
  open("/painel/atendimento");

  const row = await screen.findByRole("link", { name: /Maria/ });
  expect(row).toHaveTextContent("Cliente irritado");
  expect(row).toHaveTextContent("Espera há 5 min");
  expect(screen.getByRole("link", { name: /José/ })).toHaveTextContent("Respondida");
  expect(screen.getByRole("link", { name: /Atendimento/ })).toHaveTextContent("1 esperando");
});

test("falha ao enviar mantém o texto, e tentar de novo usa a mesma chave", async () => {
  const state = liveConversation("bot");
  const bodies: Schemas["HumanReply"][] = [];
  server.use(
    http.post("*/api/conversations/c1/messages", async ({ request }) => {
      const body = (await request.json()) as Schemas["HumanReply"];
      bodies.push(body);
      if (bodies.length === 1) return fail(502, "A mensagem não foi entregue ao cliente.");
      const message: Schemas["MessageItem"] = {
        id: "m1",
        role: "human",
        content: body.text,
        model: null,
        sources: null,
        created_at: "2027-01-04T12:00:00Z",
      };
      state.status = "human";
      state.messages = [message];
      return HttpResponse.json(message, { status: 201 });
    }),
  );
  const user = open("/painel/conversas/c1");
  const box = await screen.findByLabelText("Resposta");
  expect(screen.getByText(/você assume a conversa/)).toBeVisible();

  await user.type(box, "Oi, Maria!{Enter}");
  expect(await screen.findByRole("alert")).toHaveTextContent("não foi entregue");
  expect(box).toHaveValue("Oi, Maria!");

  await user.click(screen.getByRole("button", { name: "Enviar" }));
  expect(await screen.findByText("Oi, Maria!", { selector: "li p" })).toBeVisible();
  expect(box).toHaveValue("");
  expect(bodies[1]).toEqual(bodies[0]);
  expect(screen.getByRole("button", { name: "Encerrar atendimento" })).toBeVisible();
});

test("encerrar devolve a conversa ao bot", async () => {
  const state = liveConversation("human");
  server.use(
    http.post("*/api/conversations/c1/finish", () => {
      state.status = "bot";
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const user = open("/painel/conversas/c1");

  await user.click(await screen.findByRole("button", { name: "Encerrar atendimento" }));

  expect(await screen.findByText("Com o bot")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Encerrar atendimento" })).toBeNull();
});

test("conversa encerrada não aceita resposta", async () => {
  liveConversation("closed");
  open("/painel/conversas/c1");

  expect(await screen.findByText("Encerrada")).toBeVisible();
  expect(screen.queryByLabelText("Resposta")).toBeNull();
});

// --- agendamentos ---

test("agendamentos aparecem por dia, no fuso do negócio", async () => {
  const booking = {
    id: "b1",
    starts_at: "2027-01-05T01:30:00Z",
    resource: "João",
    label: "Corte",
    customer_name: "Maria",
    channel: "telegram",
    conversation_id: "c1",
  } satisfies Schemas["BookingItem"];
  server.use(
    http.get("*/api/bookings", () =>
      HttpResponse.json({
        timezone: "America/Sao_Paulo",
        items: [
          booking,
          { ...booking, id: "b2", starts_at: "2027-01-05T13:00:00Z", conversation_id: null },
        ],
      }),
    ),
  );
  open("/painel/agendamentos");

  const monday = await screen.findByRole("region", { name: "segunda-feira, 04/01" });
  expect(monday).toHaveTextContent("22:30");
  expect(within(monday).getByRole("link", { name: "Ver conversa de Maria" })).toBeVisible();
  const tuesday = screen.getByRole("region", { name: "terça-feira, 05/01" });
  expect(within(tuesday).queryByRole("link")).toBeNull();
});

// --- liga e desliga ---

test("desligar o bot pede confirmação e deixa um aviso na tela", async () => {
  const sent: unknown[] = [];
  server.use(
    http.put("*/api/bot", async ({ request }) => {
      const body = await request.json();
      sent.push(body);
      return HttpResponse.json(body);
    }),
  );
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  const user = open("/painel/documentos");
  const toggle = await screen.findByRole("switch", { name: "Bot" });

  await user.click(toggle);
  expect(sent).toEqual([]);
  await user.click(toggle);

  expect(await screen.findByText(/O bot está desligado/)).toBeVisible();
  expect(toggle).not.toBeChecked();
  await user.click(toggle); // ligar não pergunta
  await waitFor(() => expect(toggle).toBeChecked());
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(sent).toEqual([{ enabled: false }, { enabled: true }]);
});

// --- documentos ---

test("envia um documento, que aparece processando", async () => {
  const documents: ReturnType<typeof makeDocument>[] = [];
  let sent: string | undefined;
  server.use(
    http.get("*/api/documents", () => HttpResponse.json(documents)),
    http.post("*/api/documents", async ({ request }) => {
      const file = (await request.formData()).get("file");
      sent = file instanceof File ? file.name : undefined;
      documents.push(makeDocument({ status: "pending", chunks: 0 }));
      return HttpResponse.json(documents[0], { status: 202 });
    }),
  );
  const user = open("/painel/documentos");
  await screen.findByText("Nenhum documento");

  await user.upload(screen.getByLabelText("Escolher documento"), new File(["# Oi"], "precos.md"));

  expect(await screen.findByText("Processando")).toBeVisible();
  expect(sent).toBe("precos.md");
});

test("mostra por que um documento falhou e por que um envio foi recusado", async () => {
  server.use(
    http.get("*/api/documents", () =>
      HttpResponse.json([makeDocument({ status: "failed", error: "PDF escaneado, sem texto." })]),
    ),
    http.post("*/api/documents", () => fail(409, "Este arquivo já foi enviado.")),
  );
  const user = open("/painel/documentos");
  expect(await screen.findByText("PDF escaneado, sem texto.")).toBeVisible();

  await user.upload(screen.getByLabelText("Escolher documento"), new File(["x"], "precos.md"));

  expect(await screen.findByRole("alert")).toHaveTextContent("já foi enviado");
});

test("só apaga depois de confirmar, e nunca o que vem do seed", async () => {
  const removed: string[] = [];
  server.use(
    http.get("*/api/documents", () =>
      HttpResponse.json([
        makeDocument(),
        makeDocument({ id: "d2", title: "Regras", managed: true }),
      ]),
    ),
    http.delete("*/api/documents/:id", ({ params }) => {
      removed.push(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  const user = open("/painel/documentos");
  const button = await screen.findByRole("button", { name: "Apagar Preços" });

  await user.click(button);
  expect(removed).toEqual([]);
  await user.click(button);

  await waitFor(() => expect(removed).toEqual(["d1"]));
  expect(confirm).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("button", { name: "Apagar Regras" })).toBeNull();
});

// --- chat do site ---

type Chat = Schemas["ChatState"];

/** Uma API de chat falsa, que grava a pergunta e responde quando o teste manda. */
function liveChat(start: Partial<Chat> = {}) {
  const chat: Chat = {
    business: "Negócio Teste",
    waiting: false,
    with_human: false,
    messages: [],
    ...start,
  };
  const asked: Schemas["ChatQuestion"][] = [];
  server.use(
    http.get("*/api/chat", () => HttpResponse.json(chat)),
    http.post("*/api/chat/messages", async ({ request }) => {
      asked.push((await request.json()) as Schemas["ChatQuestion"]);
      return new HttpResponse(null, { status: 202 });
    }),
  );
  const at = "2027-01-04T12:00:00Z";
  function answer(text: string) {
    const last = asked.at(-1);
    if (!last) throw new Error("nenhuma pergunta chegou");
    chat.messages.push(
      { id: last.id, role: "customer", text: last.text, created_at: at },
      { id: `r${asked.length}`, role: "bot", text, created_at: at },
    );
  }
  return { chat, asked, answer };
}

test("o chat abre sem login, mostra a espera e depois a resposta", async () => {
  server.use(loggedOut);
  const { answer } = liveChat();
  const user = open("/chat");
  expect(await screen.findByRole("heading", { name: "Negócio Teste" })).toBeVisible();

  await user.type(screen.getByLabelText("Mensagem"), "oi{Enter}");
  expect(await screen.findByText("Escrevendo a resposta…")).toBeInTheDocument();
  await user.type(screen.getByLabelText("Mensagem"), "outra");
  expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();

  answer("Olá! Como posso ajudar?");
  expect(await screen.findByText("Olá! Como posso ajudar?", {}, { timeout: 3000 })).toBeVisible();
  expect(screen.queryByText("Escrevendo a resposta…")).toBeNull();
  // A provisória deu lugar à gravada, sem aparecer duas vezes
  expect(screen.getAllByText("oi")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Enviar" })).toBeEnabled();
});

test("uma sugestão envia a pergunta pronta", async () => {
  const { asked } = liveChat();
  const user = open("/chat");

  await user.click(await screen.findByRole("button", { name: "Quero agendar" }));

  await waitFor(() => expect(asked.map((item) => item.text)).toEqual(["Quero agendar"]));
  expect(screen.queryByText("Como posso ajudar?")).toBeNull();
});

test.each([
  [503, "O chat está fora do ar."],
  [429, "Muitas mensagens em pouco tempo. Tente de novo em 40 segundos."],
])("o chat explica a recusa %i e mantém o texto", async (status, reason) => {
  liveChat();
  server.use(http.post("*/api/chat/messages", () => fail(status, reason)));
  const user = open("/chat");

  await user.type(await screen.findByLabelText("Mensagem"), "oi{Enter}");

  expect(await screen.findByRole("alert")).toHaveTextContent(reason);
  expect(screen.getByLabelText("Mensagem")).toHaveValue("oi");
});

test("mostra quando quem responde é uma pessoa", async () => {
  liveChat({
    with_human: true,
    messages: [{ id: "1", role: "human", text: "Sou a Ana.", created_at: "2027-01-04T12:00:00Z" }],
  });
  open("/chat");

  expect(await screen.findByText("Você está com um atendente")).toBeVisible();
  expect(screen.getByText("Atendente")).toBeVisible();
});

test("explica a demora quando o servidor está acordando, e abre sozinha", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    liveChat();
    server.use(
      http.get("*/api/chat", () => new HttpResponse("<html>", { status: 502 }), { once: true }),
    );
    open("/chat");

    await vi.advanceTimersByTimeAsync(4100);
    expect(await screen.findByText(/está acordando/)).toBeVisible();

    await vi.advanceTimersByTimeAsync(3000);
    expect(await screen.findByText("Como posso ajudar?")).toBeVisible();
  } finally {
    vi.useRealTimers();
  }
});

test("um horário livre vira uma mensagem pedindo a reserva", async () => {
  const { asked } = liveChat();
  const message = "Quero agendar corte: João, terça-feira, 05/01, às 9h";
  server.use(
    http.get("*/api/chat/slots", () =>
      HttpResponse.json([
        {
          resource: "João",
          label: "corte",
          when: "terça-feira, 05/01, às 9h",
          vacancies: 1,
          message,
        },
      ]),
    ),
  );
  const user = open("/chat");

  await user.click(await screen.findByRole("button", { name: /João/ }));

  await waitFor(() => expect(asked.map((item) => item.text)).toEqual([message]));
});

test("começar outra conversa pede confirmação e limpa a tela", async () => {
  const { chat } = liveChat({
    messages: [{ id: "1", role: "bot", text: "Olá!", created_at: "2027-01-04T12:00:00Z" }],
  });
  server.use(
    http.post("*/api/chat/restart", () => {
      chat.messages = [];
      return new HttpResponse(null, { status: 204 });
    }),
  );
  vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  const user = open("/chat");
  const button = await screen.findByRole("button", { name: "Nova conversa" });

  await user.click(button);
  expect(screen.getByText("Olá!")).toBeVisible();
  await user.click(button);

  expect(await screen.findByText("Como posso ajudar?")).toBeVisible();
  expect(screen.queryByText("Olá!")).toBeNull();
});

// --- página inicial ---

const EMPTY_CHAT = {
  business: "Negócio Teste",
  waiting: false,
  with_human: false,
  messages: [],
} satisfies Schemas["ChatState"];

test("a página inicial conversa de verdade e fica com o título do projeto", async () => {
  const sent = vi.fn();
  server.use(
    loggedOut,
    http.get("*/api/chat", () => HttpResponse.json(EMPTY_CHAT)),
    http.post("*/api/chat/messages", async ({ request }) => {
      sent(await request.json());
      return new HttpResponse(null, { status: 202 });
    }),
  );
  const user = open("/");

  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Um assistente que atende");
  const question = screen.getByRole("button", {
    name: "Sou estudante, tenho desconto no plano anual?",
  });
  await waitFor(() => expect(question).toBeEnabled());
  await user.click(question);

  await waitFor(() =>
    expect(sent).toHaveBeenCalledWith(
      expect.objectContaining({ text: "Sou estudante, tenho desconto no plano anual?" }),
    ),
  );
  const chat = screen.getByRole("region", { name: "Chat de demonstração" });
  expect(
    await within(chat).findByText("Sou estudante, tenho desconto no plano anual?"),
  ).toBeVisible();
  // O negócio é só o exemplo: o nome dele aparece no chat, e não na aba
  expect(await within(chat).findByText("Negócio Teste")).toBeVisible();
  expect(document.title).toBe("Assistente de atendimento para empresas");
});

test("a página inicial abre com a conversa limpa, mesmo para quem já conversou", async () => {
  const { chat } = liveChat();
  const at = "2027-01-04T12:00:00Z";
  chat.messages.push({ id: "m1", role: "bot", text: "Resposta antiga", created_at: at });
  // Na primeira tentativa o bot ainda está respondendo
  const restart = vi.fn(() => {
    if (restart.mock.calls.length === 1) return fail(409, "Espere a resposta chegar.");
    chat.messages = [];
    return new HttpResponse(null, { status: 204 });
  });
  chat.waiting = true;
  server.use(http.post("*/api/chat/restart", restart));
  const user = open("/");

  expect(await screen.findByText("Como posso ajudar?", {}, { timeout: 3000 })).toBeVisible();
  expect(screen.queryByText("Resposta antiga")).toBeNull();
  expect(restart).toHaveBeenCalledTimes(2);

  // Depois de limpa, a conversa desta visita não é apagada de novo
  chat.waiting = false;
  await user.type(screen.getByLabelText("Mensagem"), "oi{Enter}");
  expect(await screen.findByText("oi")).toBeVisible();
  expect(restart).toHaveBeenCalledTimes(2);
});

test("com a API fora do ar, a página inicial continua legível", async () => {
  server.use(http.get("*/api/chat", () => fail(500, "Erro interno")));
  open("/");

  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.getByRole("heading", { name: /70 de 70/ })).toBeVisible();
  expect(
    screen.getByRole("button", { name: "Sou estudante, tenho desconto no plano anual?" }),
  ).toBeDisabled();
});

test("um endereço que não existe leva à página inicial", async () => {
  server.use(http.get("*/api/chat", () => HttpResponse.json(EMPTY_CHAT)));
  open("/nao-existe");

  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Um assistente");
});
