import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { client, errorMessage, unwrap } from "../../api/client";
import { Empty, ErrorNotice, Loading, Page } from "../../components/ui";
import { channelName, clockIn, dayIn } from "../../lib/format";
import { useAttendance } from "../attendance/queries";
import { QueueRow } from "../attendance/QueueRow";
import { useBookings } from "../bookings/queries";

const SHOWN = 5;

/** O que o atendente precisa ver ao chegar: quem espera, o que vem na agenda e o dia. */
export function HomePage() {
  const queue = useAttendance();
  const bookings = useBookings();
  const waiting = queue.data?.filter((item) => item.waiting_since) ?? [];
  const timezone = bookings.data?.timezone ?? "UTC";

  return (
    <Page title={headline(queue.data && waiting.length)}>
      <Today />
      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-[3fr_2fr]">
        <Section title="Esperando atendente" to="/painel/atendimento">
          {queue.isPending && <Loading />}
          {queue.isError && <ErrorNotice>{errorMessage(queue.error)}</ErrorNotice>}
          {queue.isSuccess && waiting.length === 0 && (
            <Empty title="Fila vazia">O bot está cuidando das conversas.</Empty>
          )}
          <ul className="divide-line divide-y">
            {waiting.slice(0, SHOWN).map((item) => (
              <li key={item.conversation_id}>
                <QueueRow item={item} />
              </li>
            ))}
          </ul>
        </Section>

        <Section title="Próximas reservas" to="/painel/agendamentos">
          {bookings.isPending && <Loading />}
          {bookings.isError && <ErrorNotice>{errorMessage(bookings.error)}</ErrorNotice>}
          {bookings.data?.items.length === 0 && <Empty title="Nenhuma reserva" />}
          <ul className="divide-line divide-y">
            {bookings.data?.items.slice(0, SHOWN).map((item) => (
              <li key={item.id} className="py-3">
                <p className="font-medium">
                  {item.resource}, {clockIn(item.starts_at, timezone)}
                </p>
                <p className="text-muted text-sm">
                  {item.customer_name} · {dayIn(item.starts_at, timezone)}
                </p>
              </li>
            ))}
          </ul>
        </Section>
      </div>
    </Page>
  );
}

function headline(waiting: number | undefined) {
  if (waiting === undefined) return "Início";
  if (waiting === 0) return "Ninguém esperando";
  return waiting === 1 ? "1 pessoa esperando você" : `${waiting} pessoas esperando você`;
}

function Today() {
  const overview = useQuery({
    queryKey: ["overview"],
    queryFn: () => unwrap(client.GET("/api/overview")),
    refetchInterval: 15000,
  });
  if (overview.isError) return <ErrorNotice>{errorMessage(overview.error)}</ErrorNotice>;
  if (!overview.data) return null;

  const { conversations, handed_off, channels } = overview.data;
  if (conversations === 0) return <p className="text-muted">Hoje ainda ninguém escreveu.</p>;
  return (
    <p className="text-muted max-w-prose">
      Hoje o bot recebeu{" "}
      <strong className="text-ink">
        {conversations} {conversations === 1 ? "conversa" : "conversas"}
      </strong>{" "}
      e passou <strong className="text-ink">{handed_off}</strong> para um atendente.{" "}
      {channels.map((item) => `${channelName(item.channel)}: ${item.conversations}`).join(", ")}.
    </p>
  );
}

function Section({ title, to, children }: { title: string; to: string; children: ReactNode }) {
  return (
    <section aria-label={title}>
      <div className="border-line flex items-baseline justify-between border-b pb-2">
        <h2 className="font-semibold">{title}</h2>
        <Link to={to} aria-label={`Ver tudo: ${title}`} className="text-accent text-sm">
          Ver tudo
        </Link>
      </div>
      {children}
    </section>
  );
}
