import { LoaderCircle, Trash2, Upload } from "lucide-react";
import { useRef, type ChangeEvent } from "react";

import { errorMessage } from "../../api/client";
import { Badge, Button, Empty, ErrorNotice, Loading } from "../../components/ui";
import { fullMoment } from "../../lib/format";
import { useDeleteDocument, useDocuments, useUploadDocument, type DocumentItem } from "./queries";

const MAX_BYTES = 5 * 1024 * 1024;

export function DocumentsPage() {
  const documents = useDocuments();
  const upload = useUploadDocument();
  const remove = useDeleteDocument();
  const input = useRef<HTMLInputElement>(null);

  function send(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    // Limpa o campo: sem isso, escolher o mesmo arquivo de novo não faria nada
    event.target.value = "";
    if (file) upload.mutate(file);
  }

  function confirmRemoval(item: DocumentItem) {
    const question = `Apagar "${item.title}"? O bot deixa de usar este documento.`;
    if (window.confirm(question)) remove.mutate(item.id);
  }

  const error = upload.error ?? remove.error ?? documents.error;
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-4xl space-y-4 p-4 md:p-8">
        {/* relative: prende o campo escondido aqui, senão ele estica a página inteira */}
        <header className="relative flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold">Documentos</h1>
            <p className="text-sm text-stone-500">
              É daqui que o bot tira as respostas. PDF, .md ou .txt, até {MAX_BYTES / 1024 / 1024}{" "}
              MB.
            </p>
          </div>
          <input
            ref={input}
            type="file"
            accept=".pdf,.md,.txt"
            onChange={send}
            aria-label="Escolher documento"
            className="sr-only"
            tabIndex={-1}
          />
          <Button onClick={() => input.current?.click()} disabled={upload.isPending}>
            <Upload className="size-4" aria-hidden />
            {upload.isPending ? "Enviando…" : "Enviar documento"}
          </Button>
        </header>

        {error && <ErrorNotice>{errorMessage(error)}</ErrorNotice>}

        <div className="overflow-hidden rounded-xl border border-stone-200 bg-white">
          {documents.isPending && <Loading />}
          {documents.data?.length === 0 && (
            <Empty title="Nenhum documento">Sem documentos, o bot não tem o que responder.</Empty>
          )}
          <ul className="divide-y divide-stone-100">
            {documents.data?.map((item) => (
              <li key={item.id} className="flex items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{item.title}</p>
                  <p className="truncate text-sm text-stone-500">
                    {item.filename} · {fullMoment(item.created_at)}
                    {item.status === "ready" &&
                      ` · ${item.chunks} ${item.chunks === 1 ? "trecho" : "trechos"}`}
                  </p>
                  {item.error && <p className="mt-1 text-sm text-red-700">{item.error}</p>}
                </div>
                <DocumentStatus status={item.status} />
                {item.managed ? (
                  <span
                    title="Vem da pasta seed/ do projeto e só muda por lá"
                    className="w-9 text-center text-xs text-stone-400"
                  >
                    seed
                  </span>
                ) : (
                  <button
                    type="button"
                    aria-label={`Apagar ${item.title}`}
                    onClick={() => confirmRemoval(item)}
                    disabled={remove.isPending}
                    className="rounded-lg p-2 text-stone-500 transition hover:bg-red-50 hover:text-red-700"
                  >
                    <Trash2 className="size-5" aria-hidden />
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

function DocumentStatus({ status }: { status: DocumentItem["status"] }) {
  if (status === "ready") return <Badge tone="good">Pronto</Badge>;
  if (status === "failed") return <Badge tone="bad">Com erro</Badge>;
  return (
    <Badge tone="waiting">
      <LoaderCircle className="size-3 animate-spin" aria-hidden />
      Processando
    </Badge>
  );
}
