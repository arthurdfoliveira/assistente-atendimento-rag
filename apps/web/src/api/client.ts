import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const GENERIC_ERROR = "Algo deu errado. Tente de novo.";
const OFFLINE = "Não foi possível falar com o servidor.";

// O endereço é o da própria página: em desenvolvimento, o Vite repassa /api para a API
export const client = createClient<paths>({
  baseUrl: globalThis.location.origin,
  // Busca a função na hora do uso, para os testes poderem trocá-la
  fetch: (request) => globalThis.fetch(request),
});

type Result<T> = { data?: T; error?: unknown; response: Response };

/** Devolve os dados ou levanta um ApiError com uma mensagem que dá para mostrar. */
export async function unwrap<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>;
  try {
    result = await request;
  } catch {
    throw new ApiError(0, OFFLINE);
  }
  if (!result.response.ok) {
    throw new ApiError(result.response.status, readDetail(result.error));
  }
  return result.data as T;
}

function readDetail(error: unknown): string {
  // Erros nossos vêm como texto; os de validação do FastAPI vêm como lista
  if (typeof error === "object" && error !== null && "detail" in error) {
    if (typeof error.detail === "string") return error.detail;
  }
  return GENERIC_ERROR;
}

export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : GENERIC_ERROR;
}
