import { CalendarDays } from "lucide-react";
import { useState } from "react";

import { Logo, useBrand } from "../brand/brand";
import { Conversation } from "./Conversation";
import { useChat, useOpenings } from "./queries";

export function ChatPage() {
  const chat = useChat();
  const { state, busy } = chat;
  const brand = useBrand();
  const openings = useOpenings();
  const [showSlots, setShowSlots] = useState(false);

  function ask(text: string) {
    setShowSlots(false);
    chat.ask(text);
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
        <Conversation chat={chat} />
      </div>
    </main>
  );
}

const DISCLAIMER = "Demonstração: negócio e dados fictícios. Não escreva informações pessoais.";
