import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { client, unwrap, type Schemas } from "../../api/client";

export type ChatMessage = Pick<Schemas["ChatMessage"], "id" | "role" | "text">;

const CHAT_KEY = ["chat"];
const WAITING_MS = 1000;
// Parado, só um atendente poderia escrever. O TanStack Query já pausa com a aba escondida
const IDLE_MS = 5000;
// Se a mensagem não aparecer gravada até aqui, o worker está fora do ar
const GIVE_UP_MS = 120_000;

/** A conversa do visitante. Quem ele é vem do cookie, que o JavaScript não enxerga. */
export function useChat() {
  const queryClient = useQueryClient();
  // Enviadas que a API aceitou, mas o worker talvez ainda não tenha gravado
  const [sent, setSent] = useState<(ChatMessage & { at: number })[]>([]);

  const state = useQuery({
    queryKey: CHAT_KEY,
    queryFn: () => unwrap(client.GET("/api/chat")),
    refetchInterval: (query) => {
      const data = query.state.data;
      return data?.waiting || missingFrom(data, sent).some(isFresh) ? WAITING_MS : IDLE_MS;
    },
  });

  const send = useMutation({
    mutationFn: (body: Schemas["ChatQuestion"]) =>
      unwrap(client.POST("/api/chat/messages", { body })),
    onSuccess: (_, { id, text }) => {
      setSent((items) => [...items, { id, text: text.trim(), role: "customer", at: Date.now() }]);
      return queryClient.invalidateQueries({ queryKey: CHAT_KEY });
    },
  });

  const missing = missingFrom(state.data, sent);
  return {
    state,
    send,
    messages: [...(state.data?.messages ?? []), ...missing] satisfies ChatMessage[],
    waiting: Boolean(state.data?.waiting) || missing.some(isFresh),
  };
}

function missingFrom<T extends { id: string }>(data: Schemas["ChatState"] | undefined, sent: T[]) {
  const saved = new Set(data?.messages.map((item) => item.id));
  return sent.filter((item) => !saved.has(item.id));
}

function isFresh(item: { at: number }) {
  return Date.now() - item.at < GIVE_UP_MS;
}
