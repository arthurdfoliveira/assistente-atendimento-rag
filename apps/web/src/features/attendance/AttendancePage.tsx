import { Link } from "react-router";

import { errorMessage } from "../../api/client";
import { Badge, Empty, ErrorNotice, Loading } from "../../components/ui";
import { channelName, elapsed } from "../../lib/format";
import { useAttendance, type QueueItem } from "./queries";

const REASONS = {
  requested: "Pediu atendente",
  upset: "Cliente irritado",
  unanswered: "O bot não soube responder",
} as const satisfies Record<NonNullable<QueueItem["reason"]>, string>;

export function AttendancePage() {
  const queue = useAttendance();
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-4 p-4 md:p-8">
        <header>
          <h1 className="text-lg font-semibold">Atendimento</h1>
          <p className="text-sm text-stone-500">
            Conversas em que o bot está calado. Quem espera há mais tempo aparece primeiro.
          </p>
        </header>

        {queue.isError && <ErrorNotice>{errorMessage(queue.error)}</ErrorNotice>}

        <div className="overflow-hidden rounded-xl border border-stone-200 bg-white">
          {queue.isPending && <Loading />}
          {queue.data?.length === 0 && (
            <Empty title="Ninguém esperando">
              Quando alguém pedir um atendente, a conversa aparece aqui.
            </Empty>
          )}
          <ul className="divide-y divide-stone-100">
            {queue.data?.map((item) => (
              <li key={item.conversation_id}>
                <Row item={item} />
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

function Row({ item }: { item: QueueItem }) {
  return (
    <Link
      to={`/painel/conversas/${item.conversation_id}`}
      className="flex items-center gap-3 px-4 py-3 transition hover:bg-stone-50"
    >
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.customer_name ?? "Visitante"}</p>
        <p className="truncate text-sm text-stone-600">{item.last_message}</p>
        <p className="mt-1 text-xs text-stone-500">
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
