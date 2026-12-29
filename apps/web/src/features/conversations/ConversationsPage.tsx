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
  { value: "human", label: "Com atendente" },
];

export function ConversationsPage() {
  const { id } = useParams();
  return (
    <div className="flex h-full">
      {/* No celular, uma coluna por vez: a lista ou a conversa */}
      <div
        className={`border-line w-full flex-col md:flex md:w-80 md:border-r lg:w-96 ${id ? "hidden" : "flex"}`}
      >
        <ConversationList />
      </div>
      <div className={`min-w-0 flex-1 ${id ? "block" : "hidden md:block"}`}>
        {id ? (
          <Thread key={id} id={id} />
        ) : (
          <div className="px-4">
            <Empty title="Escolha uma conversa">Ela aparece aqui, do começo ao fim.</Empty>
          </div>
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
      <div className="px-4 pt-4 pb-3 md:pt-6">
        <h1 className="font-display text-xl">Conversas</h1>
        <div role="group" aria-label="Filtrar conversas" className="mt-3 flex flex-wrap gap-5">
          {FILTERS.map(({ value, label }) => (
            <button
              key={label}
              type="button"
              aria-pressed={status === value}
              onClick={() => setStatus(value)}
              className="text-muted hover:text-ink aria-pressed:border-accent aria-pressed:text-ink border-b-2 border-transparent pb-1 text-sm font-medium transition"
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
          <div className="px-4">
            <Empty title={status ? "Nenhuma com atendente" : "Nenhuma conversa ainda"}>
              {status
                ? undefined
                : "Assim que alguém escrever para o bot, a conversa aparece aqui."}
            </Empty>
          </div>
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
            className="text-accent hover:bg-surface w-full p-3 text-sm font-medium"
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
        `border-line block border-t px-4 py-3 transition ${isActive ? "bg-raised" : "hover:bg-surface"}`
      }
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate font-medium">{item.customer_name ?? "Visitante"}</span>
        <time dateTime={item.last_message_at} className="text-muted shrink-0 text-xs">
          {shortMoment(item.last_message_at)}
        </time>
      </div>
      <p className="text-muted mt-0.5 truncate text-sm">{item.last_message}</p>
      <div className="text-muted mt-2 flex items-center gap-2 text-xs">
        <StatusBadge status={item.status} />
        {channelName(item.channel)}
      </div>
    </NavLink>
  );
}
