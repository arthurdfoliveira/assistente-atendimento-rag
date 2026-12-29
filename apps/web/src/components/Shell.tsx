import {
  CalendarDays,
  FileText,
  Headset,
  LayoutDashboard,
  LogOut,
  MessagesSquare,
} from "lucide-react";
import { NavLink, Outlet } from "react-router";

import { useAttendance } from "../features/attendance/queries";
import { useLogout, type CurrentUser } from "../features/auth/session";
import { BotOffBanner, BotSwitch } from "../features/bot/BotSwitch";
import { Logo } from "../features/brand/brand";

const LINKS = [
  { to: "/painel/inicio", label: "Início", icon: LayoutDashboard },
  { to: "/painel/conversas", label: "Conversas", icon: MessagesSquare },
  { to: "/painel/atendimento", label: "Atendimento", icon: Headset },
  { to: "/painel/agendamentos", label: "Agenda", icon: CalendarDays },
  { to: "/painel/documentos", label: "Documentos", icon: FileText },
];

/** No computador, o menu fica ao lado. No celular, embaixo, perto do polegar. */
export function Shell({ user }: { user: CurrentUser }) {
  const logout = useLogout();

  return (
    <div className="grid h-dvh grid-cols-[1fr_auto] grid-rows-[auto_1fr_auto] overflow-hidden md:grid-cols-[14rem_1fr]">
      <div className="flex min-w-0 items-center gap-3 px-4 py-3 md:px-5 md:pt-6 md:pb-8">
        <Logo />
        <p className="font-display truncate text-sm">{user.business}</p>
      </div>

      <nav
        aria-label="Principal"
        className="border-line col-span-2 row-start-3 grid grid-cols-5 border-t md:col-span-1 md:row-start-2 md:flex md:flex-col md:gap-1 md:border-0 md:px-3"
      >
        {LINKS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `relative flex flex-col items-center gap-1 px-1 py-2 text-[0.6875rem] font-medium transition md:flex-row md:gap-3 md:rounded-md md:px-3 md:py-2.5 md:text-sm ${
                isActive ? "text-accent md:bg-surface" : "text-muted hover:text-ink"
              }`
            }
          >
            <Icon className="size-5 shrink-0 md:size-4" aria-hidden />
            {label}
            {to === "/painel/atendimento" && <WaitingCount />}
          </NavLink>
        ))}
      </nav>

      <div className="col-start-2 row-start-1 flex items-center px-2 md:col-start-1 md:row-start-3 md:block md:px-3 md:pb-5">
        <BotSwitch />
        <button
          type="button"
          onClick={() => logout.mutate()}
          disabled={logout.isPending}
          className="text-muted hover:text-ink flex items-center gap-3 rounded-md px-3 py-2 text-sm transition md:w-full"
        >
          <LogOut className="size-4 shrink-0" aria-hidden />
          <span className="max-md:sr-only">Sair</span>
          <span className="ml-auto truncate text-xs max-md:hidden" aria-hidden>
            {user.name}
          </span>
        </button>
      </div>

      <div className="border-line col-span-2 row-start-2 flex min-h-0 min-w-0 flex-col max-md:border-t md:col-span-1 md:col-start-2 md:row-span-3 md:row-start-1 md:border-l">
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
    <span className="bg-warn text-ground rounded-full px-1.5 text-xs font-bold max-md:absolute max-md:top-1 max-md:left-1/2 max-md:ml-2 md:ml-auto">
      {waiting}
      <span className="sr-only"> esperando</span>
    </span>
  );
}
