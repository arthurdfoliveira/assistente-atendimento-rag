import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, client, unwrap, type Schemas } from "../../api/client";

export type CurrentUser = Schemas["CurrentUser"];

export const SESSION_KEY = ["session"];

/** Quem está logado, ou null. O cookie é httpOnly, então só a API sabe responder. */
export function useSession() {
  return useQuery({
    queryKey: SESSION_KEY,
    queryFn: async (): Promise<CurrentUser | null> => {
      try {
        return await unwrap(client.GET("/api/auth/me"));
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: Infinity,
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["LoginRequest"]) => unwrap(client.POST("/api/auth/login", { body })),
    onSuccess: (user) => queryClient.setQueryData(SESSION_KEY, user),
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(client.POST("/api/auth/logout")),
    onSuccess: () => {
      queryClient.setQueryData(SESSION_KEY, null);
      // Apaga o resto da memória: a próxima pessoa neste computador não pode vê-lo
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== SESSION_KEY[0] });
    },
  });
}
