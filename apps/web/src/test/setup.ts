import "@testing-library/jest-dom/vitest";

import { File } from "node:buffer";

import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, vi } from "vitest";

import { server } from "./server";

// O jsdom não desenha a página, então não sabe rolar
Element.prototype.scrollIntoView = vi.fn();

// Uma chamada que o teste não previu é erro, e não uma ida à rede
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());

// O jsdom troca FormData e File pelos dele, que o fetch do Node não entende. No
// navegador os três são da mesma família, então aqui voltam a ser os do Node.
const { constructor } = await new Response(new URLSearchParams("a=1")).formData();
vi.stubGlobal("FormData", constructor);
vi.stubGlobal("File", File);
