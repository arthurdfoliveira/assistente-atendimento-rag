import { Navigate, Route, Routes } from "react-router";

import { errorMessage } from "./api/client";
import { Shell } from "./components/Shell";
import { ErrorNotice, Loading } from "./components/ui";
import { LoginPage } from "./features/auth/LoginPage";
import { useSession } from "./features/auth/session";
import { ConversationsPage } from "./features/conversations/ConversationsPage";
import { DocumentsPage } from "./features/documents/DocumentsPage";

export function App() {
  return (
    <Routes>
      <Route path="/painel/*" element={<Panel />} />
      {/* A landing page pública entra aqui na sessão 16 */}
      <Route path="*" element={<Navigate to="/painel" replace />} />
    </Routes>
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
        <Route path="conversas/:id?" element={<ConversationsPage />} />
        <Route path="documentos" element={<DocumentsPage />} />
        <Route path="*" element={<Navigate to="/painel/conversas" replace />} />
      </Route>
    </Routes>
  );
}
