import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";

import type { Schemas } from "../api/client";

export const USER: Schemas["CurrentUser"] = {
  name: "Ana",
  email: "ana@teste.com",
  business: "Negócio Teste",
};

export function makeDocument(changes: Partial<Schemas["DocumentItem"]> = {}) {
  return {
    id: "d1",
    title: "Preços",
    filename: "precos.md",
    status: "ready",
    error: null,
    chunks: 3,
    created_at: "2027-01-04T12:00:00Z",
    managed: false,
    ...changes,
  } satisfies Schemas["DocumentItem"];
}

export const CONVERSATION = {
  id: "c1",
  channel: "telegram",
  customer_name: "Maria",
  status: "human",
  last_message: "tem alguém aí?",
  last_message_at: "2027-01-04T12:00:00Z",
} satisfies Schemas["ConversationItem"];

/** Uma API falsa com alguém logado e nada cadastrado. Cada teste troca o que precisa. */
export const server = setupServer(
  http.get("*/api/auth/me", () => HttpResponse.json(USER)),
  http.get("*/api/documents", () => HttpResponse.json([])),
  http.get("*/api/attendance", () => HttpResponse.json([])),
  http.get("*/api/bookings", () => HttpResponse.json({ timezone: "UTC", items: [] })),
  http.get("*/api/bot", () => HttpResponse.json({ enabled: true })),
  http.get("*/api/conversations", () => HttpResponse.json({ items: [], has_more: false })),
);

export function fail(status: number, detail: string) {
  return HttpResponse.json({ detail }, { status });
}
