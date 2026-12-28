import { Send } from "lucide-react";
import { useState, type KeyboardEvent, type SubmitEvent } from "react";

import { errorMessage } from "../../api/client";
import { Button, ErrorNotice } from "../../components/ui";
import { useSendMessage, type Status } from "./queries";

const MAX_CHARS = 2000;

export function Composer({ id, status }: { id: string; status: Status }) {
  const send = useSendMessage(id);
  const [text, setText] = useState("");
  // Identifica este envio. Tentar de novo depois de uma falha usa a mesma chave, e a API
  // não manda duas vezes; mudar o texto cria outra, porque já é outra mensagem.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const ready = text.trim() !== "" && !send.isPending;

  function change(value: string) {
    setText(value);
    setKey(crypto.randomUUID());
  }

  function submit(event?: SubmitEvent) {
    event?.preventDefault();
    // Só limpa quando o canal aceitou: em uma falha, o texto continua na caixa
    if (ready) send.mutate({ id: key, text }, { onSuccess: () => change("") });
  }

  function onKeyDown(event: KeyboardEvent) {
    // isComposing: o Enter que só confirma um acento ou emoji não envia
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="border-t border-stone-200 bg-white p-3">
      <div className="mx-auto max-w-2xl space-y-2">
        {send.isError && <ErrorNotice>{errorMessage(send.error)}</ErrorNotice>}
        {status === "bot" && (
          <p className="text-xs text-stone-500">
            Ao responder, você assume a conversa e o bot para de responder a este cliente.
          </p>
        )}
        <div className="flex items-end gap-2">
          <textarea
            aria-label="Resposta"
            placeholder="Escreva para o cliente"
            rows={2}
            maxLength={MAX_CHARS}
            value={text}
            // readOnly, e não disabled: o cursor continua na caixa depois do envio
            readOnly={send.isPending}
            onChange={(event) => change(event.target.value)}
            onKeyDown={onKeyDown}
            className="focus:border-brand-700 min-w-0 flex-1 resize-none rounded-lg border border-stone-300 px-3 py-2 text-sm outline-none"
          />
          <Button type="submit" disabled={!ready}>
            <Send className="size-4" aria-hidden />
            {send.isPending ? "Enviando…" : "Enviar"}
          </Button>
        </div>
      </div>
    </form>
  );
}
