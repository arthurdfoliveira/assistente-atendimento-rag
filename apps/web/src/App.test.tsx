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
            created_at: "2027-01-04T12:00:00Z",
          },
          {
            id: "2",
            role: "bot",
            content: "Olá!",
            model: "modelo-x",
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
