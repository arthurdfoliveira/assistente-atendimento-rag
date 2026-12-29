import { errorMessage } from "../../api/client";
import { Empty, ErrorNotice, Loading, Page } from "../../components/ui";
import { useAttendance } from "./queries";
import { QueueRow } from "./QueueRow";

export function AttendancePage() {
  const queue = useAttendance();

  return (
    <Page
      title="Atendimento"
      description="Conversas em que o bot está calado. Quem espera há mais tempo aparece primeiro."
    >
      {queue.isError && <ErrorNotice>{errorMessage(queue.error)}</ErrorNotice>}
      {queue.isPending && <Loading />}
      {queue.data?.length === 0 && (
        <Empty title="Ninguém esperando">
          Quando alguém pedir um atendente, a conversa aparece aqui.
        </Empty>
      )}
      <ul className="divide-line divide-y">
        {queue.data?.map((item) => (
          <li key={item.conversation_id}>
            <QueueRow item={item} />
          </li>
        ))}
      </ul>
    </Page>
  );
}
