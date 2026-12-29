import { LoaderCircle, Trash2, Upload } from "lucide-react";
import { useRef, type ChangeEvent } from "react";

import { errorMessage } from "../../api/client";
import { Badge, Button, Empty, ErrorNotice, Loading, Page } from "../../components/ui";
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
    <Page
      title="Documentos"
      description={`É daqui que o bot tira as respostas. PDF, .md ou .txt, até ${MAX_BYTES / 1024 / 1024} MB.`}
      action={
        <>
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
        </>
      }
    >
      {error && <ErrorNotice>{errorMessage(error)}</ErrorNotice>}
      {documents.isPending && <Loading />}
      {documents.data?.length === 0 && (
        <Empty title="Nenhum documento">Sem documentos, o bot não tem o que responder.</Empty>
      )}
      <ul className="divide-line divide-y">
        {documents.data?.map((item) => (
          <li key={item.id} className="flex items-center gap-3 py-3">
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{item.title}</p>
              <p className="text-muted truncate text-sm">
                {item.filename} · {fullMoment(item.created_at)}
                {item.status === "ready" &&
                  ` · ${item.chunks} ${item.chunks === 1 ? "trecho" : "trechos"}`}
              </p>
              {item.error && <p className="text-bad mt-1 text-sm">{item.error}</p>}
            </div>
            <DocumentStatus status={item.status} />
            {item.managed ? (
              <span
                title="Vem da pasta seed/ do projeto e só muda por lá"
                className="text-muted w-9 text-center text-xs"
              >
                seed
              </span>
            ) : (
              <button
                type="button"
                aria-label={`Apagar ${item.title}`}
                onClick={() => confirmRemoval(item)}
                disabled={remove.isPending}
                className="text-muted hover:bg-raised hover:text-bad rounded-lg p-2 transition"
              >
                <Trash2 className="size-5" aria-hidden />
              </button>
            )}
          </li>
        ))}
      </ul>
    </Page>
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
