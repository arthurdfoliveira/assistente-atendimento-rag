import { Navigate, Route, Routes } from "react-router";

import { errorMessage } from "./api/client";
import { Shell } from "./components/Shell";
import { ErrorNotice, Loading } from "./components/ui";
import { AttendancePage } from "./features/attendance/AttendancePage";
import { LoginPage } from "./features/auth/LoginPage";
import { useSession } from "./features/auth/session";
import { BookingsPage } from "./features/bookings/BookingsPage";
import { BrandTheme } from "./features/brand/brand";
import { ChatPage } from "./features/chat/ChatPage";
import { ConversationsPage } from "./features/conversations/ConversationsPage";
import { DocumentsPage } from "./features/documents/DocumentsPage";
import { HomePage } from "./features/home/HomePage";
import { LandingPage } from "./features/landing/LandingPage";

export function App() {
  return (
    <>
      <BrandTheme />
      <Routes>
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/painel/*" element={<Panel />} />
        <Route path="/" element={<LandingPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}

/** Tudo dentro do painel exige login. Esconder a tela é conforto: quem protege é a API. */
function Panel() {
  const session = useSession();
  if (session.isPending) return <Loading />;
  if (session.isError) {
    return (
      <main className="mx-auto max-w-sm p-8">
        <ErrorNotice>{errorMessage(session.error)}</ErrorNotice>
      </main>
    );
  }
  if (session.data === null) return <LoginPage />;

  return (
    <Routes>
      <Route element={<Shell user={session.data} />}>
        <Route path="inicio" element={<HomePage />} />
        <Route path="conversas/:id?" element={<ConversationsPage />} />
        <Route path="atendimento" element={<AttendancePage />} />
        <Route path="agendamentos" element={<BookingsPage />} />
        <Route path="documentos" element={<DocumentsPage />} />
        <Route path="*" element={<Navigate to="/painel/inicio" replace />} />
      </Route>
    </Routes>
  );
}
