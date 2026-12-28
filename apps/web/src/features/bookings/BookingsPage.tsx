import { Link } from "react-router";

import { errorMessage } from "../../api/client";
import { Empty, ErrorNotice, Loading } from "../../components/ui";
import { channelName, clockIn, dayIn } from "../../lib/format";
import { useBookings, type BookingItem } from "./queries";

export function BookingsPage() {
  const bookings = useBookings();
  const timezone = bookings.data?.timezone ?? "UTC";
  const days = groupByDay(bookings.data?.items ?? [], timezone);
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-4 p-4 md:p-8">
        <header>
          <h1 className="text-lg font-semibold">Agendamentos</h1>
          <p className="text-sm text-stone-500">Reservas confirmadas, de hoje em diante.</p>
        </header>

        {bookings.isError && <ErrorNotice>{errorMessage(bookings.error)}</ErrorNotice>}
        {bookings.isPending && <Loading />}
        {bookings.data?.items.length === 0 && (
          <div className="rounded-xl border border-stone-200 bg-white">
            <Empty title="Nenhuma reserva">
              O que os clientes agendarem com o bot aparece aqui.
            </Empty>
          </div>
        )}

        {days.map(([day, items]) => (
          <section key={day} aria-label={day}>
            <h2 className="mb-2 text-sm font-medium text-stone-600 first-letter:uppercase">
              {day}
            </h2>
            <ul className="divide-y divide-stone-100 overflow-hidden rounded-xl border border-stone-200 bg-white">
              {items.map((item) => (
                <Row key={item.id} item={item} timezone={timezone} />
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}

function Row({ item, timezone }: { item: BookingItem; timezone: string }) {
  return (
    <li className="flex items-center gap-4 px-4 py-3">
      <time dateTime={item.starts_at} className="w-12 shrink-0 font-semibold tabular-nums">
        {clockIn(item.starts_at, timezone)}
      </time>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.customer_name}</p>
        <p className="truncate text-sm text-stone-600">
          {item.resource} · {item.label}
        </p>
      </div>
      <div className="shrink-0 text-right text-xs text-stone-500">
        <p>{channelName(item.channel)}</p>
        {item.conversation_id && (
          <Link
            to={`/painel/conversas/${item.conversation_id}`}
            aria-label={`Ver conversa de ${item.customer_name}`}
            className="text-brand-700 font-medium"
          >
            Ver conversa
          </Link>
        )}
      </div>
    </li>
  );
}

/** A API já manda em ordem: basta juntar os vizinhos do mesmo dia. */
function groupByDay(items: BookingItem[], timezone: string): [string, BookingItem[]][] {
  const days = new Map<string, BookingItem[]>();
  for (const item of items) {
    const day = dayIn(item.starts_at, timezone);
    days.set(day, [...(days.get(day) ?? []), item]);
  }
  return [...days];
}
