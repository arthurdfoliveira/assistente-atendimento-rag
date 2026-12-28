import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router";
import { expect, test, vi } from "vitest";

import { App } from "./App";
import { createQueryClient } from "./queryClient";
import { CONVERSATION, fail, makeDocument, server, USER } from "./test/server";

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

test("o filtro pede só quem espera atendente", async () => {
  server.use(
    http.get("*/api/conversations", ({ request }) => {
      const waiting = new URL(request.url).searchParams.get("status") === "human";
      return HttpResponse.json({ items: waiting ? [CONVERSATION] : [], has_more: false });
    }),
  );
  const user = open("/painel/conversas");
  await screen.findByText("Nenhuma conversa ainda");

  await user.click(screen.getByRole("button", { name: "Esperando atendente" }));

  expect(await screen.findByRole("link", { name: /Maria/ })).toBeVisible();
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
