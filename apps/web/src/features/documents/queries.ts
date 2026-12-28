import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { client, unwrap, type Schemas } from "../../api/client";

export type DocumentItem = Schemas["DocumentItem"];

const DOCUMENTS_KEY = ["documents"];

export function useDocuments() {
  return useQuery({
    queryKey: DOCUMENTS_KEY,
    queryFn: () => unwrap(client.GET("/api/documents")),
    // Só fica consultando enquanto há algo processando
    refetchInterval: (query) =>
      query.state.data?.some((item) => item.status === "pending") ? 2000 : false,
  });
}

export function useUploadDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) =>
      unwrap(
        client.POST("/api/documents", {
          // O tipo gerado descreve o arquivo como texto; o envio real é multipart
          body: { file: file as unknown as string },
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", file);
            return form;
          },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
  });
}

export function useDeleteDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        client.DELETE("/api/documents/{document_id}", { params: { path: { document_id: id } } }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
  });
}
