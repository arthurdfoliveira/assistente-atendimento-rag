import { Send } from "lucide-react";
import { useState, type KeyboardEvent, type SubmitEvent } from "react";

import { errorMessage } from "../api/client";
import { Button, ErrorNotice } from "./ui";

type Draft = { id: string; text: string };

type Props = {
  label: string;
  placeholder: string;
  maxLength: number;
  hint?: string;
  pending: boolean;
  /** Falso segura o envio, mas deixa escrever a próxima mensagem. */
  canSend?: boolean;
  error: Error | null;
  /** Só chama `onSent` quando a mensagem foi aceita: em uma falha, o texto fica na caixa. */
  onSend: (draft: Draft, onSent: () => void) => void;
};

/** A caixa de escrever, usada pelo atendente no painel e pelo visitante no chat. */
export function MessageBox({
  label,
  placeholder,
  maxLength,
  hint,
  pending,
  canSend = true,
  error,
  onSend,
}: Props) {
  const [text, setText] = useState("");
  // Identifica este envio. Tentar de novo depois de uma falha usa a mesma chave, e a API
  // não manda duas vezes; mudar o texto cria outra, porque já é outra mensagem.
  const [id, setId] = useState(() => crypto.randomUUID());
  const ready = text.trim() !== "" && !pending && canSend;

  function change(value: string) {
    setText(value);
    setId(crypto.randomUUID());
  }

  function submit(event?: SubmitEvent) {
    event?.preventDefault();
    if (ready) onSend({ id, text }, () => change(""));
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
        {error && <ErrorNotice>{errorMessage(error)}</ErrorNotice>}
        {hint && <p className="text-xs text-stone-500">{hint}</p>}
        <div className="flex items-end gap-2">
          <textarea
            aria-label={label}
            placeholder={placeholder}
            rows={2}
            maxLength={maxLength}
            value={text}
            // readOnly, e não disabled: o cursor continua na caixa depois do envio
            readOnly={pending}
            onChange={(event) => change(event.target.value)}
            onKeyDown={onKeyDown}
            className="focus:border-brand-700 min-w-0 flex-1 resize-none rounded-lg border border-stone-300 px-3 py-2 text-sm outline-none"
          />
          <Button type="submit" disabled={!ready}>
            <Send className="size-4" aria-hidden />
            {pending ? "Enviando…" : "Enviar"}
          </Button>
        </div>
      </div>
    </form>
  );
}
