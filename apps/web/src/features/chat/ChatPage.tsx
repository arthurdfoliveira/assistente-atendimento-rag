import { useEffect, useRef, useState } from "react";

import { errorMessage } from "../../api/client";
import { MessageBox } from "../../components/MessageBox";
import { ErrorNotice, Loading } from "../../components/ui";
import { useChat, type ChatMessage } from "./queries";

// Servem para qualquer negócio: nada aqui pode citar um nicho
const PATIENCE_MS = 4000;
const SUGGESTIONS = ["Qual o horário de funcionamento?", "Quanto custa?", "Quero agendar"];

export function ChatPage() {
  const { state, send, messages, waiting } = useChat();
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, waiting]);

  return (
    <main className="mx-auto flex h-dvh max-w-2xl flex-col bg-white sm:border-x sm:border-stone-200">
      <header className="border-b border-stone-200 px-4 py-3">
        <h1 className="font-semibold">{state.data?.business ?? "Atendimento"}</h1>
        <p className="text-xs text-stone-500">
          {state.data?.with_human ? "Você está com um atendente" : "Assistente virtual, com IA"}
        </p>
      </header>
      <p className="bg-amber-50 px-4 py-2 text-xs text-amber-900">
        Demonstração: o negócio e os dados são fictícios. Não escreva informações pessoais.
      </p>

      <div className="min-h-0 flex-1 overflow-y-auto bg-stone-50 p-4">
        {state.isPending && <Waking />}
        {state.isError && <ErrorNotice>{errorMessage(state.error)}</ErrorNotice>}
        {state.isSuccess && messages.length === 0 && (
          <div className="py-8 text-center">
            <p className="font-medium text-stone-700">Como posso ajudar?</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {SUGGESTIONS.map((text) => (
                <button
                  key={text}
                  type="button"
                  disabled={send.isPending}
                  onClick={() => send.mutate({ id: crypto.randomUUID(), text })}
                  className="text-brand-800 rounded-full border border-stone-300 bg-white px-3 py-1.5 text-sm transition hover:bg-stone-100 disabled:opacity-60"
                >
                  {text}
                </button>
              ))}
            </div>
          </div>
        )}
        {/* role="log": o leitor de tela anuncia cada resposta que chega */}
        <ol role="log" aria-label="Conversa" className="space-y-3">
          {messages.map((message) => (
            <Bubble key={message.id} message={message} />
          ))}
        </ol>
        {waiting && <Typing />}
        <div ref={end} />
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
    </main>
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
    <p role="status" className="py-8 text-center text-sm text-stone-600">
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
      {message.role === "human" && <span className="mb-1 text-xs text-stone-500">Atendente</span>}
      <p
        className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm break-words whitespace-pre-wrap ${
          mine ? "bg-brand-700 text-white" : "border border-stone-200 bg-white"
        }`}
      >
        {message.text}
      </p>
    </li>
  );
}

function Typing() {
  return (
    <p
      role="status"
      className="mt-3 flex w-fit gap-1 rounded-2xl border border-stone-200 bg-white p-3"
    >
      <span className="sr-only">Escrevendo a resposta…</span>
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          aria-hidden
          style={{ animationDelay: `${delay}ms` }}
          className="size-1.5 rounded-full bg-stone-400 motion-safe:animate-bounce"
        />
      ))}
    </p>
  );
}
