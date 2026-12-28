import { errorMessage } from "../../api/client";
import { ErrorNotice } from "../../components/ui";
import { useBot, useSetBot } from "./queries";

const QUESTION =
  "Desligar o bot? Ele para de responder a todos os clientes, que recebem um aviso de indisponível.";

export function BotSwitch() {
  const bot = useBot();
  const setBot = useSetBot();
  if (!bot.data) return null;

  const { enabled } = bot.data;
  function toggle() {
    // Ligar não assusta ninguém; desligar afeta todos os clientes
    if (!enabled || window.confirm(QUESTION)) setBot.mutate(!enabled);
  }
  return (
    <div>
      <button
        type="button"
        role="switch"
        aria-checked={enabled}
        aria-label="Bot"
        onClick={toggle}
        disabled={setBot.isPending}
        className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-stone-600 transition hover:bg-stone-100 md:w-full"
      >
        <span
          aria-hidden
          className={`flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition ${enabled ? "bg-brand-700 justify-end" : "justify-start bg-stone-400"}`}
        >
          <span className="size-4 rounded-full bg-white" />
        </span>
        <span className="max-sm:sr-only">{enabled ? "Bot ligado" : "Bot desligado"}</span>
      </button>
      {setBot.isError && <ErrorNotice>{errorMessage(setBot.error)}</ErrorNotice>}
    </div>
  );
}

/** Aparece em todas as telas: esquecer o bot desligado deixaria os clientes sem resposta. */
export function BotOffBanner() {
  const bot = useBot();
  if (bot.data?.enabled !== false) return null;
  return (
    <p role="status" className="bg-amber-100 px-4 py-2 text-center text-sm text-amber-900">
      O bot está desligado. Os clientes só são atendidos por aqui.
    </p>
  );
}
