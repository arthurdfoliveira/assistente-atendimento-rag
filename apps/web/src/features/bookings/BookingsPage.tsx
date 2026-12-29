import { Link } from "react-router";

import { errorMessage } from "../../api/client";
import { Empty, ErrorNotice, Loading, Page } from "../../components/ui";
import { channelName, clockIn, dayIn } from "../../lib/format";
import { useBookings, type BookingItem } from "./queries";

export function BookingsPage() {
  const bookings = useBookings();
  const timezone = bookings.data?.timezone ?? "UTC";
  const days = groupByDay(bookings.data?.items ?? [], timezone);
  return (
    <Page title="Agenda" description="Reservas confirmadas, de hoje em diante.">
      {bookings.isError && <ErrorNotice>{errorMessage(bookings.error)}</ErrorNotice>}
      {bookings.isPending && <Loading />}
      {bookings.data?.items.length === 0 && (
        <Empty title="Nenhuma reserva">O que os clientes agendarem com o bot aparece aqui.</Empty>
      )}
      {days.map(([day, items]) => (
        <section key={day} aria-label={day}>
          <h2 className="border-line border-b pb-2 font-semibold first-letter:uppercase">{day}</h2>
          <ul className="divide-line divide-y">
            {items.map((item) => (
              <Row key={item.id} item={item} timezone={timezone} />
            ))}
          </ul>
        </section>
      ))}
    </Page>
  );
}

function Row({ item, timezone }: { item: BookingItem; timezone: string }) {
  return (
    <li className="flex items-center gap-4 py-3">
      <time dateTime={item.starts_at} className="w-12 shrink-0 font-semibold tabular-nums">
        {clockIn(item.starts_at, timezone)}
      </time>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.customer_name}</p>
        <p className="text-muted truncate text-sm">
          {item.resource} · {item.label}
        </p>
      </div>
      <div className="text-muted shrink-0 text-right text-xs">
        <p>{channelName(item.channel)}</p>
        {item.conversation_id && (
          <Link
            to={`/painel/conversas/${item.conversation_id}`}
            aria-label={`Ver conversa de ${item.customer_name}`}
            className="text-accent font-medium"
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
