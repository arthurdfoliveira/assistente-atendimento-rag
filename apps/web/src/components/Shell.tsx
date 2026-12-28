import { CalendarDays, FileText, Headset, LogOut, MessagesSquare } from "lucide-react";
import { NavLink, Outlet } from "react-router";

import { useAttendance } from "../features/attendance/queries";
import { useLogout, type CurrentUser } from "../features/auth/session";
import { BotOffBanner, BotSwitch } from "../features/bot/BotSwitch";

const LINKS = [
  { to: "/painel/conversas", label: "Conversas", icon: MessagesSquare },
  { to: "/painel/atendimento", label: "Atendimento", icon: Headset },
  { to: "/painel/agendamentos", label: "Agendamentos", icon: CalendarDays },
  { to: "/painel/documentos", label: "Documentos", icon: FileText },
];

export function Shell({ user }: { user: CurrentUser }) {
  const logout = useLogout();
  return (
    <div className="flex h-dvh flex-col overflow-hidden md:flex-row">
      <header className="flex shrink-0 items-center gap-1 border-b border-stone-200 bg-white px-3 py-2 md:w-60 md:flex-col md:items-stretch md:border-r md:border-b-0 md:p-4">
        <div className="mr-auto min-w-0 md:mr-0 md:mb-6 md:px-2">
          <p className="truncate font-semibold">{user.business}</p>
          <p className="hidden text-xs text-stone-500 md:block">Painel de atendimento</p>
        </div>

        <nav aria-label="Principal" className="flex gap-1 md:flex-col">
          {LINKS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm font-medium transition ${
                  isActive ? "bg-brand-50 text-brand-800" : "text-stone-600 hover:bg-stone-100"
                }`
              }
            >
              <Icon className="size-4 shrink-0" aria-hidden />
              <span className="max-md:sr-only">{label}</span>
              {to === "/painel/atendimento" && <WaitingCount />}
            </NavLink>
          ))}
        </nav>

        <div className="flex md:mt-auto md:block md:border-t md:border-stone-200 md:pt-3">
          <BotSwitch />
          <p className="hidden truncate px-2.5 text-sm text-stone-600 md:block">{user.name}</p>
          <button
            type="button"
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
            className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-stone-600 transition hover:bg-stone-100 md:w-full"
          >
            <LogOut className="size-4 shrink-0" aria-hidden />
            <span className="max-sm:sr-only">Sair</span>
          </button>
        </div>
      </header>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <BotOffBanner />
        <main className="min-h-0 flex-1">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function WaitingCount() {
  const queue = useAttendance();
  const waiting = queue.data?.filter((item) => item.waiting_since).length ?? 0;
  if (waiting === 0) return null;
  return (
    <span className="rounded-full bg-amber-500 px-1.5 text-xs font-semibold text-stone-950 md:ml-auto">
      {waiting}
      <span className="sr-only"> esperando</span>
    </span>
  );
}
