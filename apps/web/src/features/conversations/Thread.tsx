import { ArrowLeft } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link } from "react-router";

import { errorMessage } from "../../api/client";
import { ErrorNotice, Loading } from "../../components/ui";
import { channelName, fullMoment } from "../../lib/format";
import { Composer } from "./Composer";
import { useConversation, useFinishAttendance, type MessageItem } from "./queries";
import { StatusBadge } from "./StatusBadge";

export function Thread({ id }: { id: string }) {
  const conversation = useConversation(id);
  const finish = useFinishAttendance(id);
  const end = useRef<HTMLDivElement>(null);
  const count = conversation.data?.messages.length ?? 0;

  // Vai para o fim ao abrir e quando chega mensagem, mas não a cada atualização: quem
  // está lendo o começo não pode ser puxado para baixo.
  useEffect(() => {
    if (count > 0) end.current?.scrollIntoView({ block: "end" });
  }, [count]);

  if (conversation.isPending) return <Loading label="Abrindo a conversa" />;
  if (conversation.isError) {
    return (
      <div className="space-y-4 p-4">
        <ErrorNotice>{errorMessage(conversation.error)}</ErrorNotice>
        <Link to="/painel/conversas" className="text-brand-700 text-sm font-medium">
          Voltar para a lista
        </Link>
      </div>
    );
  }

  const { customer_name, channel, status, messages } = conversation.data;
  return (
    <section aria-label="Conversa" className="flex h-full flex-col">
      <header className="flex items-center gap-3 border-b border-stone-200 bg-white px-4 py-3">
        <Link
          to="/painel/conversas"
          aria-label="Voltar para a lista"
          className="-ml-1 rounded-lg p-1 text-stone-600 hover:bg-stone-100 md:hidden"
        >
          <ArrowLeft className="size-5" aria-hidden />
        </Link>
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-semibold">{customer_name ?? "Visitante"}</h2>
          <p className="text-xs text-stone-500">{channelName(channel)}</p>
        </div>
        <StatusBadge status={status} />
        {status === "human" && (
          <button
            type="button"
            aria-label="Encerrar atendimento"
            onClick={() => finish.mutate()}
            disabled={finish.isPending}
            className="shrink-0 rounded-lg border border-stone-300 px-3 py-1.5 text-sm font-medium transition hover:bg-stone-50 disabled:opacity-60"
          >
            Encerrar
          </button>
        )}
      </header>
      {finish.isError && (
        <div className="p-3">
          <ErrorNotice>{errorMessage(finish.error)}</ErrorNotice>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <ol className="mx-auto max-w-2xl space-y-3">
          {messages.map((message) => (
            <Bubble key={message.id} message={message} />
          ))}
        </ol>
        <div ref={end} />
      </div>

      {status !== "closed" && <Composer id={id} status={status} />}
    </section>
  );
}

const AUTHORS = { customer: "Cliente", bot: "Bot", human: "Atendente" };

function Bubble({ message }: { message: MessageItem }) {
  const fromCustomer = message.role === "customer";
  const colors = {
    customer: "border border-stone-200 bg-white",
    bot: "bg-brand-700 text-white",
    human: "bg-stone-800 text-white",
  }[message.role];
  return (
    <li className={`flex flex-col ${fromCustomer ? "items-start" : "items-end"}`}>
      {/* pre-wrap mantém as quebras de linha. O React já escapa o texto: o que o cliente
          escrever nunca vira HTML. */}
      <p
        className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm break-words whitespace-pre-wrap ${colors}`}
      >
        {message.content}
      </p>
      <p className="mt-1 px-1 text-xs text-stone-500">
        {AUTHORS[message.role]} · {fullMoment(message.created_at)}
        {message.model && ` · ${message.model}`}
      </p>
    </li>
  );
}
