import { Badge } from "../../components/ui";
import type { Status } from "./queries";

const STATUS = {
  bot: { tone: "good", label: "Com o bot" },
  human: { tone: "waiting", label: "Espera atendente" },
  closed: { tone: "neutral", label: "Encerrada" },
} as const satisfies Record<Status, unknown>;

export function StatusBadge({ status }: { status: Status }) {
  return <Badge tone={STATUS[status].tone}>{STATUS[status].label}</Badge>;
}
