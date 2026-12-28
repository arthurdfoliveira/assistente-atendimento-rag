import { useQuery } from "@tanstack/react-query";

import { client, unwrap, type Schemas } from "../../api/client";

export type QueueItem = Schemas["QueueItem"];

export const ATTENDANCE_KEY = ["attendance"];

/** A fila. O menu e a tela usam a mesma chave, então é uma consulta só para os dois. */
export function useAttendance() {
  return useQuery({
    queryKey: ATTENDANCE_KEY,
    queryFn: () => unwrap(client.GET("/api/attendance")),
    refetchInterval: 5000,
  });
}
