import { useState, type SubmitEvent } from "react";

import { errorMessage } from "../../api/client";
import { Button, ErrorNotice } from "../../components/ui";
import { useLogin } from "./session";

const FIELD =
  "mt-1 w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base focus:border-brand-600";

export function LoginPage() {
  const login = useLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  function submit(event: SubmitEvent) {
    event.preventDefault();
    login.mutate({ email, password });
  }

  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <form
        onSubmit={submit}
        className="w-full max-w-sm space-y-4 rounded-2xl border border-stone-200 bg-white p-6 shadow-sm"
      >
        <div>
          <h1 className="text-xl font-semibold">Painel de atendimento</h1>
          <p className="mt-1 text-sm text-stone-500">Entre para ver conversas e documentos.</p>
        </div>

        {login.isError && <ErrorNotice>{errorMessage(login.error)}</ErrorNotice>}

        <label className="block text-sm font-medium">
          E-mail
          <input
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className={FIELD}
          />
        </label>
        <label className="block text-sm font-medium">
          Senha
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className={FIELD}
          />
        </label>

        <Button type="submit" disabled={login.isPending} className="w-full">
          {login.isPending ? "Entrando…" : "Entrar"}
        </Button>
      </form>
    </main>
  );
}
