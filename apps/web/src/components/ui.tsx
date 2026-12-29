import { CircleAlert, LoaderCircle } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

export function Button({ className = "", ...props }: ComponentProps<"button">) {
  return (
    <button
      className={`bg-accent text-ground inline-flex items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-semibold transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40 ${className}`}
      {...props}
    />
  );
}

const TONES = {
  neutral: "text-muted",
  good: "text-good",
  waiting: "text-warn",
  bad: "text-bad",
};

/** O ponto repete a cor do texto: quem não distingue as cores ainda lê a palavra. */
export function Badge({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 text-xs font-medium before:size-1.5 before:rounded-full before:bg-current ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}

export function Loading({ label = "Carregando" }: { label?: string }) {
  return (
    <p role="status" className="text-muted flex items-center justify-center gap-2 p-8 text-sm">
      <LoaderCircle className="size-4 animate-spin" aria-hidden />
      {label}…
    </p>
  );
}

export function ErrorNotice({ children }: { children: ReactNode }) {
  return (
    <p
      role="alert"
      className="border-bad/40 bg-bad/10 text-bad flex items-start gap-2 rounded-md border p-3 text-sm"
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="py-8">
      <p className="font-semibold">{title}</p>
      {children && <p className="text-muted mt-1 max-w-sm text-sm">{children}</p>}
    </div>
  );
}

/** A moldura das telas do painel que são uma página só. */
export function Page({
  title,
  description,
  action,
  children,
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-5xl space-y-6 p-4 md:p-10">
        {/* relative: prende campos escondidos aqui, senão eles esticam a página inteira */}
        <header className="relative flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="font-display text-2xl md:text-3xl">{title}</h1>
            {description && <p className="text-muted mt-2 max-w-prose text-sm">{description}</p>}
          </div>
          {action}
        </header>
        {children}
      </div>
    </div>
  );
}
