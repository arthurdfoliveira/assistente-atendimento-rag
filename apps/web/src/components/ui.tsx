import { CircleAlert, LoaderCircle } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

export function Button({ className = "", ...props }: ComponentProps<"button">) {
  return (
    <button
      className={`bg-brand-700 hover:bg-brand-800 inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium text-white transition disabled:cursor-not-allowed disabled:opacity-60 ${className}`}
      {...props}
    />
  );
}

const TONES = {
  neutral: "bg-stone-100 text-stone-700",
  good: "bg-brand-100 text-brand-800",
  waiting: "bg-amber-100 text-amber-900",
  bad: "bg-red-100 text-red-800",
};

export function Badge({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}

export function Loading({ label = "Carregando" }: { label?: string }) {
  return (
    <p role="status" className="flex items-center justify-center gap-2 p-8 text-sm text-stone-500">
      <LoaderCircle className="size-4 animate-spin" aria-hidden />
      {label}…
    </p>
  );
}

export function ErrorNotice({ children }: { children: ReactNode }) {
  return (
    <p
      role="alert"
      className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="p-10 text-center">
      <p className="font-medium text-stone-700">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-sm text-sm text-stone-500">{children}</p>}
    </div>
  );
}
