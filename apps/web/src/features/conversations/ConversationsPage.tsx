import { useState } from "react";
import { NavLink, useParams } from "react-router";

import { errorMessage } from "../../api/client";
import { Empty, ErrorNotice, Loading } from "../../components/ui";
import { channelName, shortMoment } from "../../lib/format";
import { useConversations, type ConversationItem, type Status } from "./queries";
import { StatusBadge } from "./StatusBadge";
import { Thread } from "./Thread";

const FILTERS: { value: Status | null; label: string }[] = [
  { value: null, label: "Todas" },
  { value: "human", label: "Esperando atendente" },
];

export function ConversationsPage() {
  const { id } = useParams();
  return (
    <div className="flex h-full">
      {/* No celular, uma coluna por vez: a lista ou a conversa */}
      <div
        className={`w-full flex-col border-r border-stone-200 bg-white md:flex md:w-80 lg:w-96 ${id ? "hidden" : "flex"}`}
      >
        <ConversationList />
      </div>
      <div className={`min-w-0 flex-1 ${id ? "block" : "hidden md:block"}`}>
        {id ? (
          <Thread key={id} id={id} />
        ) : (
          <Empty title="Escolha uma conversa">Ela aparece aqui, do começo ao fim.</Empty>
        )}
      </div>
    </div>
  );
}

function ConversationList() {
  const [status, setStatus] = useState<Status | null>(null);
  const list = useConversations(status);
  const items = list.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <>
      <div className="border-b border-stone-200 p-4">
        <h1 className="text-lg font-semibold">Conversas</h1>
        <div role="group" aria-label="Filtrar conversas" className="mt-3 flex flex-wrap gap-2">
          {FILTERS.map(({ value, label }) => (
            <button
              key={label}
              type="button"
              aria-pressed={status === value}
              onClick={() => setStatus(value)}
              className="aria-pressed:border-brand-700 aria-pressed:bg-brand-700 rounded-full border border-stone-300 px-3 py-1 text-sm transition hover:bg-stone-50 aria-pressed:text-white"
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {list.isError && (
          <div className="p-4">
            <ErrorNotice>{errorMessage(list.error)}</ErrorNotice>
          </div>
        )}
        {list.isPending && <Loading />}
        {list.isSuccess && items.length === 0 && (
          <Empty title={status ? "Ninguém esperando" : "Nenhuma conversa ainda"}>
            {status ? undefined : "Assim que alguém escrever para o bot, a conversa aparece aqui."}
          </Empty>
        )}
        <ul>
          {items.map((item) => (
            <li key={item.id}>
              <Row item={item} />
            </li>
          ))}
        </ul>
        {list.hasNextPage && (
          <button
            type="button"
            onClick={() => void list.fetchNextPage()}
            disabled={list.isFetchingNextPage}
            className="text-brand-700 w-full p-3 text-sm font-medium hover:bg-stone-50"
          >
            {list.isFetchingNextPage ? "Carregando…" : "Ver mais antigas"}
          </button>
        )}
      </div>
    </>
  );
}

function Row({ item }: { item: ConversationItem }) {
  return (
    <NavLink
      to={`/painel/conversas/${item.id}`}
      className={({ isActive }) =>
        `block border-b border-stone-100 px-4 py-3 transition ${isActive ? "bg-brand-50" : "hover:bg-stone-50"}`
      }
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate font-medium">{item.customer_name ?? "Sem nome"}</span>
        <time dateTime={item.last_message_at} className="shrink-0 text-xs text-stone-500">
          {shortMoment(item.last_message_at)}
        </time>
      </div>
      <p className="mt-0.5 truncate text-sm text-stone-600">{item.last_message}</p>
      <div className="mt-2 flex items-center gap-2 text-xs text-stone-500">
        <StatusBadge status={item.status} />
        {channelName(item.channel)}
      </div>
    </NavLink>
  );
}
