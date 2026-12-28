import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { client, unwrap } from "../../api/client";

const BOT_KEY = ["bot"];

export function useBot() {
  return useQuery({
    queryKey: BOT_KEY,
    queryFn: () => unwrap(client.GET("/api/bot")),
    // Outra pessoa pode ter desligado em outro computador
    refetchInterval: 15000,
  });
}

export function useSetBot() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (enabled: boolean) => unwrap(client.PUT("/api/bot", { body: { enabled } })),
    onSuccess: (state) => queryClient.setQueryData(BOT_KEY, state),
  });
}
