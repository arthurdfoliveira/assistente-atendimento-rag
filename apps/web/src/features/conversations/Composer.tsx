import { MessageBox } from "../../components/MessageBox";
import { useSendMessage, type Status } from "./queries";

export function Composer({ id, status }: { id: string; status: Status }) {
  const send = useSendMessage(id);
  return (
    <MessageBox
      label="Resposta"
      placeholder="Escreva para o cliente"
      maxLength={2000}
      hint={
        status === "bot"
          ? "Ao responder, você assume a conversa e o bot para de responder a este cliente."
          : undefined
      }
      pending={send.isPending}
      error={send.error}
      onSend={(draft, onSent) => send.mutate(draft, { onSuccess: onSent })}
    />
  );
}
