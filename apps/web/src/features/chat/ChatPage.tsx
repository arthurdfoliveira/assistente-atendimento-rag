import { CalendarDays, SquarePen } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { errorMessage } from "../../api/client";
import { MessageBox } from "../../components/MessageBox";
import { ErrorNotice, Loading } from "../../components/ui";
import { clock } from "../../lib/format";
import { Logo, useBrand } from "../brand/brand";
import { useChat, useOpenings, type ChatMessage } from "./queries";

const PATIENCE_MS = 4000;

export function ChatPage() {
  const { state, send, restart, messages, waiting } = useChat();
  const brand = useBrand();
  const openings = useOpenings();
  const [showSlots, setShowSlots] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const busy = send.isPending || waiting;

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, waiting]);

  function ask(text: string) {
    setShowSlots(false);
    send.mutate({ id: crypto.randomUUID(), text });
  }

  function startOver() {
    if (window.confirm("Começar uma conversa nova? Esta some da sua tela.")) restart.mutate();
  }

  const slots = openings.data ?? [];
  return (
    <main className="grid h-dvh grid-rows-[auto_auto_1fr] lg:grid-cols-[22rem_1fr] lg:grid-rows-[auto_1fr]">
      <header className="border-line flex items-center gap-3 border-b px-4 py-3 lg:border-r lg:border-b-0 lg:px-8 lg:pt-10">
        <Logo className="size-10 lg:size-14" />
        <div className="min-w-0 flex-1">
          <h1 className="font-display truncate text-base lg:text-xl">
            {state.data?.business ?? brand.data?.name ?? "Atendimento"}
          </h1>
          <p className="text-muted text-xs">
            {state.data?.with_human ? "Você está com um atendente" : "Assistente virtual, com IA"}
          </p>
        </div>
        {slots.length > 0 && (
          <button
            type="button"
            aria-expanded={showSlots}
            aria-controls="horarios"
            onClick={() => setShowSlots(!showSlots)}
            className="text-muted hover:text-ink flex items-center gap-1.5 p-2 text-sm lg:hidden"
          >
            <CalendarDays className="size-5" aria-hidden />
            Horários
          </button>
        )}
      </header>

      <aside
        id="horarios"
        className={`border-line max-h-[60dvh] overflow-y-auto border-b px-4 py-4 lg:row-start-2 lg:flex lg:max-h-none lg:flex-col lg:border-r lg:border-b-0 lg:px-8 lg:py-10 ${showSlots ? "" : "max-lg:hidden"}`}
      >
        {slots.length > 0 && (
          <section aria-label="Próximos horários livres">
            <h2 className="font-semibold">Próximos horários livres</h2>
            <ul className="divide-line border-line mt-3 divide-y border-y">
              {slots.map((slot) => (
                <li key={slot.message}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => ask(slot.message)}
                    className="group w-full py-2.5 text-left transition disabled:opacity-50"
                  >
                    <span className="group-hover:text-accent flex justify-between gap-3 font-medium">
                      {slot.resource}
                      <span className="text-muted text-xs font-normal">
                        {slot.vacancies === 1 ? "1 vaga" : `${slot.vacancies} vagas`}
                      </span>
                    </span>
                    <span className="text-muted block text-sm first-letter:uppercase">
                      {slot.when}
                    </span>
                    <span className="text-muted block text-xs">{slot.label}</span>
                  </button>
                </li>
              ))}
            </ul>
            <p className="text-muted mt-3 text-xs">
              Toque em um horário para pedir. A reserva só vale depois que você confirmar.
            </p>
          </section>
        )}
        <p className="text-muted mt-auto pt-8 text-xs max-lg:hidden">{DISCLAIMER}</p>
      </aside>

      <div className="flex min-h-0 flex-col max-lg:row-start-3 lg:col-start-2 lg:row-span-2 lg:row-start-1">
        <p className="text-muted px-4 pt-3 text-xs lg:hidden">{DISCLAIMER}</p>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6">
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
            <div ref={end} />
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
      </div>
    </main>
  );
}

const DISCLAIMER = "Demonstração: negócio e dados fictícios. Não escreva informações pessoais.";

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
        <p className="break-words whitespace-pre-wrap">{message.text}</p>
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
