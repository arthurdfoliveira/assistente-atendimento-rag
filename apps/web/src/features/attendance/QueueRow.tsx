import { Link } from "react-router";

import { Badge } from "../../components/ui";
import { channelName, elapsed } from "../../lib/format";
import type { QueueItem } from "./queries";

const REASONS = {
  requested: "Pediu atendente",
  upset: "Cliente irritado",
  unanswered: "O bot não soube responder",
} as const satisfies Record<NonNullable<QueueItem["reason"]>, string>;

export function QueueRow({ item }: { item: QueueItem }) {
  return (
    <Link
      to={`/painel/conversas/${item.conversation_id}`}
      className="hover:bg-surface -mx-2 flex items-center gap-3 rounded-md px-2 py-3 transition"
    >
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.customer_name ?? "Visitante"}</p>
        <p className="text-muted truncate text-sm">{item.last_message}</p>
        <p className="text-muted mt-1 text-xs">
          {item.reason ? REASONS[item.reason] : "Assumida pelo painel"} ·{" "}
          {channelName(item.channel)}
        </p>
      </div>
      {item.waiting_since ? (
        <Badge tone={item.reason === "upset" ? "bad" : "waiting"}>
          Espera há {elapsed(item.waiting_since)}
        </Badge>
      ) : (
        <Badge tone="neutral">Respondida</Badge>
      )}
    </Link>
  );
}
