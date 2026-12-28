import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { client, unwrap, type Schemas } from "../../api/client";

export type Status = Schemas["ConversationStatus"];
export type ConversationItem = Schemas["ConversationItem"];
export type MessageItem = Schemas["MessageItem"];

// O bot responde em segundos: consultar de tempos em tempos basta para acompanhar
const REFRESH_MS = 5000;

export function useConversations(status: Status | null) {
  return useInfiniteQuery({
    queryKey: ["conversations", "list", status],
    queryFn: ({ pageParam }) =>
      unwrap(
        client.GET("/api/conversations", {
          params: { query: { offset: pageParam, status: status ?? undefined } },
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (last, pages) =>
      last.has_more ? pages.reduce((total, page) => total + page.items.length, 0) : undefined,
    refetchInterval: REFRESH_MS,
    placeholderData: keepPreviousData,
  });
}

export function useConversation(id: string) {
  return useQuery({
    queryKey: ["conversations", "detail", id],
    queryFn: () =>
      unwrap(
        client.GET("/api/conversations/{conversation_id}", {
          params: { path: { conversation_id: id } },
        }),
      ),
    refetchInterval: REFRESH_MS,
  });
}
