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
        className="flex items-center gap-3 rounded-md px-3 py-2 text-sm transition md:w-full"
      >
        <span
          aria-hidden
          className={`flex h-4 w-7 shrink-0 items-center rounded-full p-0.5 transition ${enabled ? "bg-good justify-end" : "bg-line justify-start"}`}
        >
          <span className={`size-3 rounded-full ${enabled ? "bg-ground" : "bg-muted"}`} />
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
    <p role="status" className="bg-warn text-ground px-4 py-2 text-sm font-medium">
      O bot está desligado. Os clientes só são atendidos por aqui.
    </p>
  );
}
