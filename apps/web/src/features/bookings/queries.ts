import { useQuery } from "@tanstack/react-query";

import { client, unwrap, type Schemas } from "../../api/client";

export type BookingItem = Schemas["BookingItem"];

export function useBookings() {
  return useQuery({
    queryKey: ["bookings"],
    queryFn: () => unwrap(client.GET("/api/bookings")),
    refetchInterval: 15000,
  });
}
