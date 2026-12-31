import { SquarePen } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { errorMessage } from "../../api/client";
import { MessageBox } from "../../components/MessageBox";
import { ErrorNotice, Loading } from "../../components/ui";
import { clock } from "../../lib/format";
import { useBrand } from "../brand/brand";
import type { ChatMessage, useChat } from "./queries";

const PATIENCE_MS = 4000;

/** As mensagens e a caixa de escrever. Ocupa o espaço que a página der, com rolagem própria. */
export function Conversation({ chat }: { chat: ReturnType<typeof useChat> }) {
  const { state, send, ask, restart, messages, waiting, busy } = chat;
  const brand = useBrand();
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Rola só a conversa: scrollIntoView levaria junto a página em volta
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages.length, waiting, state.isSuccess]);

  function startOver() {
    if (window.confirm("Começar uma conversa nova? Esta some da sua tela.")) restart.mutate();
  }

  return (
    <>
      <div ref={list} className="min-h-0 flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-end">
          {state.isPending && <Waking />}
          {state.isError && <ErrorNotice>{errorMessage(state.error)}</ErrorNotice>}
          {state.isSuccess && messages.length === 0 && (
            <Welcome
              greeting={brand.data?.greeting ?? "Como posso ajudar?"}
              suggestions={brand.data?.suggestions ?? []}
              disabled={busy}
              onAsk={ask}
            />
          )}
          {/* role="log": o leitor de tela anuncia cada resposta que chega */}
          <ol role="log" aria-label="Conversa" className="space-y-2">
            {messages.map((message) => (
              <Bubble key={message.id} message={message} />
            ))}
          </ol>
          {waiting && <Typing />}
          {messages.length > 0 && !busy && (
            <button
              type="button"
              onClick={startOver}
              disabled={restart.isPending}
              className="text-muted hover:text-ink mt-6 flex items-center gap-1.5 self-center text-xs"
            >
              <SquarePen className="size-3.5" aria-hidden />
              Nova conversa
            </button>
          )}
          {restart.isError && <ErrorNotice>{errorMessage(restart.error)}</ErrorNotice>}
        </div>
      </div>

      <MessageBox
        label="Mensagem"
        placeholder="Escreva sua mensagem"
        maxLength={1000}
        pending={send.isPending}
        // Uma pergunta por vez: duas juntas poderiam ser respondidas fora de ordem
        canSend={!waiting}
        error={send.error}
        onSend={(draft, onSent) => send.mutate(draft, { onSuccess: onSent })}
      />
    </>
  );
}

type WelcomeProps = {
  greeting: string;
  suggestions: string[];
  disabled: boolean;
  onAsk: (text: string) => void;
};

function Welcome({ greeting, suggestions, disabled, onAsk }: WelcomeProps) {
  return (
    <div className="pb-4">
      <p className="font-display text-4xl text-balance sm:text-6xl">{greeting}</p>
      <ul className="mt-8 space-y-1">
        {suggestions.map((text) => (
          <li key={text}>
            <button
              type="button"
              disabled={disabled}
              onClick={() => onAsk(text)}
              className="text-accent py-1 text-left font-medium underline-offset-4 hover:underline disabled:opacity-50"
            >
              {text}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Uma espera comum não precisa de explicação; uma longa, sim. */
function Waking() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), PATIENCE_MS);
    return () => clearTimeout(timer);
  }, []);

  if (!slow) return <Loading />;
  return (
    <p role="status" className="text-muted py-8 text-sm">
      O servidor gratuito desta demonstração estava dormindo e está acordando.
      <br />
      Pode levar até 3 minutos. A página abre sozinha quando ele estiver pronto.
    </p>
  );
}

function Bubble({ message }: { message: ChatMessage }) {
  const mine = message.role === "customer";
  return (
    <li className={`flex flex-col ${mine ? "items-end" : "items-start"}`}>
      {message.role === "human" && <span className="text-muted mb-1 text-xs">Atendente</span>}
      <div
        className={`max-w-[85%] rounded-lg px-3.5 py-2 text-[0.9375rem] leading-relaxed ${
          mine ? "bg-accent text-ground" : "bg-surface"
        }`}
      >
        <p className="break-words whitespace-pre-wrap">
          {/* O espaço que não quebra segura o "R$" junto do valor */}
          {message.text.replaceAll("R$ ", "R$\u00a0")}
        </p>
        <time
          dateTime={message.created_at}
          className={`block text-right text-[0.6875rem] ${mine ? "text-ground/80" : "text-muted"}`}
        >
          {clock(message.created_at)}
        </time>
      </div>
    </li>
  );
}

function Typing() {
  return (
    <p role="status" className="bg-surface mt-3 flex w-fit gap-1 rounded-lg p-3.5">
      <span className="sr-only">Escrevendo a resposta…</span>
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          aria-hidden
          style={{ animationDelay: `${delay}ms` }}
          className="bg-accent size-1.5 rounded-full motion-safe:animate-bounce"
        />
      ))}
    </p>
  );
}
