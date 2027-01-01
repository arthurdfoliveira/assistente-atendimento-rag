import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { ApiError, client, unwrap, type Schemas } from "../../api/client";

export type ChatMessage = Pick<Schemas["ChatMessage"], "id" | "role" | "text" | "created_at">;

const CHAT_KEY = ["chat"];
const WAITING_MS = 1000;
// Parado, só um atendente poderia escrever. O TanStack Query já pausa com a aba escondida
const IDLE_MS = 5000;
// Se a mensagem não aparecer gravada até aqui, o worker está fora do ar
const GIVE_UP_MS = 120_000;
// A hospedagem gratuita desliga a API parada, e ela leva até uns 3 minutos para voltar
const WAKE_RETRIES = 36;
const WAKE_MS = 5000;

/**
 * A conversa do visitante. Quem ele é vem do cookie, que o JavaScript não enxerga.
 *
 * `fresh`: cada abertura da página começa uma conversa nova, em vez de continuar a anterior.
 */
export function useChat({ fresh = false } = {}) {
  const queryClient = useQueryClient();
  const mustClear = useRef(fresh);
  // Enviadas que a API aceitou, mas o worker talvez ainda não tenha gravado
  const [sent, setSent] = useState<(ChatMessage & { at: number })[]>([]);

  const state = useQuery({
    queryKey: [...CHAT_KEY, { fresh }],
    queryFn: async () => {
      const current = await readChat();
      if (!mustClear.current) return current;
      // Limpa antes de mostrar: a conversa antiga não chega a aparecer
      const cleared = current.messages.length === 0 || (await closeChat());
      mustClear.current = !cleared;
      return cleared && current.messages.length > 0 ? readChat() : current;
    },
    retry: (failures, error) => isAsleep(error) && failures < WAKE_RETRIES,
    retryDelay: WAKE_MS,
    refetchInterval: (query) => {
      const data = query.state.data;
      // Quem ainda não escreveu não tem o que receber: a página inicial fica sem consultas
      if (data?.messages.length === 0 && sent.length === 0) return false;
      return data?.waiting || missingFrom(data, sent).some(isFresh) ? WAITING_MS : IDLE_MS;
    },
  });

  const send = useMutation({
    mutationFn: (body: Schemas["ChatQuestion"]) =>
      unwrap(client.POST("/api/chat/messages", { body })),
    onSuccess: (_, { id, text }) => {
      setSent((items) => [
        ...items,
        {
          id,
          text: text.trim(),
          role: "customer",
          at: Date.now(),
          created_at: new Date().toISOString(),
        },
      ]);
      return queryClient.invalidateQueries({ queryKey: CHAT_KEY });
    },
  });

  const restart = useMutation({
    mutationFn: () => unwrap(client.POST("/api/chat/restart")),
    onSuccess: () => {
      setSent([]);
      return queryClient.invalidateQueries({ queryKey: CHAT_KEY });
    },
  });

  const missing = missingFrom(state.data, sent);
  const waiting = Boolean(state.data?.waiting) || missing.some(isFresh);
  return {
    state,
    send,
    ask: (text: string) => send.mutate({ id: crypto.randomUUID(), text }),
    restart,
    messages: [...(state.data?.messages ?? []), ...missing] satisfies ChatMessage[],
    waiting,
    busy: send.isPending || waiting,
  };
}

/** Os próximos horários com vaga. Sem eles a conversa funciona igual, então um erro só some. */
export function useOpenings() {
  return useQuery({
    queryKey: ["openings"],
    queryFn: () => unwrap(client.GET("/api/chat/slots")),
    refetchInterval: 60_000,
  });
}

function readChat() {
  return unwrap(client.GET("/api/chat"));
}

/** Falso só quando o bot ainda está respondendo: a próxima consulta tenta de novo. */
async function closeChat() {
  try {
    await unwrap(client.POST("/api/chat/restart"));
  } catch (error) {
    // Em outra falha, continuar a conversa antiga é melhor do que ficar sem chat
    return !(error instanceof ApiError && error.status === 409);
  }
  return true;
}

function missingFrom<T extends { id: string }>(data: Schemas["ChatState"] | undefined, sent: T[]) {
  const saved = new Set(data?.messages.map((item) => item.id));
  return sent.filter((item) => !saved.has(item.id));
}

/** Sem resposta, ou o servidor da frente avisando que a API ainda não está de pé. */
function isAsleep(error: Error) {
  return error instanceof ApiError && [0, 502, 503, 504].includes(error.status);
}

function isFresh(item: { at: number }) {
  return Date.now() - item.at < GIVE_UP_MS;
}
