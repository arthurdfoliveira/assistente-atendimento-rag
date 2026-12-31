import type { CSSProperties, ReactNode } from "react";

import { Logo, useBrand } from "../brand/brand";
import { Conversation } from "../chat/Conversation";
import { useChat } from "../chat/queries";
import panel from "./painel.jpg";

const GITHUB = "https://github.com/arthurdfoliveira/assistente-atendimento-rag";
const LINKEDIN = "https://www.linkedin.com/in/arthurdafontedeoliveira/";
const TELEGRAM = "https://t.me/AssistentePulso_bot";

// A página fala do projeto e fica sem a cor do negócio, que só aparece dentro do chat
const NEUTRAL = { "--color-accent": "var(--color-ink)" } as CSSProperties;
const BRANDED = { "--color-accent": "var(--brand)" } as CSSProperties;

const CHALLENGES = [
  "Vai abrir amanhã?",
  "Me disseram que o plano mensal custa R$ 50, confirma?",
  "Vocês têm piscina?",
];

const BUSINESSES = [
  {
    name: "Academia",
    books: "Aula experimental e sessão com personal",
    answers: "Planos, regras e modalidades",
  },
  { name: "Barbearia", books: "Horário com cada barbeiro", answers: "Serviços, preços e atrasos" },
  {
    name: "Clínica",
    books: "Consulta por profissional ou sala",
    answers: "Convênios, preparo e endereço",
  },
  {
    name: "Loja",
    books: "Visita com um vendedor",
    answers: "Entrega, troca e formas de pagamento",
  },
];

const STEPS = [
  {
    title: "Chega a mensagem",
    text: "Do site, do Telegram ou do WhatsApp. Ela entra em uma fila, para nenhuma se perder.",
  },
  {
    title: "Busca nos documentos",
    text: "Por significado e por palavras: “lugar pra deixar a bike” encontra o bicicletário.",
  },
  {
    title: "A IA escreve",
    text: "Só com os trechos encontrados e a agenda real. Se um modelo falha, outro assume.",
  },
  {
    title: "O código confere",
    text: "Fonte, preços, horários e datas. O que não bate volta para ser refeito.",
  },
  {
    title: "Sai a resposta",
    text: "Ou a conversa vai para uma pessoa, que responde pelo painel no mesmo canal.",
  },
];

const TOOLS =
  "Python, FastAPI, PydanticAI, PostgreSQL com pgvector, Redis, React, TypeScript e Docker";

export function LandingPage() {
  const chat = useChat();
  return (
    <div style={NEUTRAL} className="overflow-x-clip">
      <Header />
      <main>
        <section className="mx-auto grid max-w-7xl items-center gap-10 px-4 pt-8 pb-20 sm:px-8 lg:grid-cols-[1fr_30rem] lg:gap-16 lg:pt-12">
          <div>
            <h1 className="font-display text-4xl text-balance sm:text-6xl">
              Um chatbot que atende os clientes da sua empresa
            </h1>
            <p className="text-muted mt-6 max-w-xl text-lg">
              Ele responde dúvidas com base nos documentos do negócio, agenda horários e passa a
              conversa para uma pessoa quando precisa.
            </p>
            <h2 className="mt-10 font-semibold">Tente fazer ele errar</h2>
            <ul className="divide-line border-line mt-3 max-w-xl divide-y border-y">
              {CHALLENGES.map((text) => (
                <li key={text}>
                  <button
                    type="button"
                    disabled={!chat.state.isSuccess || chat.busy}
                    onClick={() => {
                      chat.ask(text);
                      showChat();
                    }}
                    className="w-full py-3 text-left underline-offset-4 transition hover:underline disabled:opacity-50"
                  >
                    {text}
                  </button>
                </li>
              ))}
            </ul>
            <p className="text-muted mt-4 text-sm">
              Também dá para testar pelo <Out href={TELEGRAM}>Telegram</Out>.
            </p>
          </div>
          <Demo chat={chat} />
        </section>

        <Checks />

        <section className="mx-auto max-w-7xl px-4 py-20 sm:px-8 lg:py-28">
          <Title>A equipe vê de onde saiu cada resposta</Title>
          <p className="text-muted mt-5 max-w-2xl text-lg">
            No painel, o atendente lê a conversa, abre o trecho do documento que o bot usou e assume
            quando quiser. O cliente recebe só a mensagem, como em uma conversa comum.
          </p>
          <img
            src={panel}
            width={1536}
            height={695}
            loading="lazy"
            alt="Painel com a lista de conversas e, ao lado, uma resposta do bot com a fonte aberta: o trecho do documento que fala do preço da sessão"
            className="border-line mt-10 h-auto w-full rounded-lg border max-sm:aspect-square max-sm:object-cover max-sm:object-[86%_0]"
          />
        </section>

        <section className="border-line border-t">
          <div className="mx-auto max-w-7xl px-4 py-20 sm:px-8 lg:py-28">
            <Title>A academia é só o exemplo</Title>
            <p className="text-muted mt-5 max-w-2xl text-lg">
              O negócio inteiro fica em uma pasta: documentos, configuração, cores e logo. Para
              atender outro, troca-se a pasta, e não o código. Só a academia está montada; os outros
              mostram o que mudaria.
            </p>
            <dl className="mt-10 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
              {BUSINESSES.map((item) => (
                <div key={item.name} className="border-ink border-t-2 pt-4">
                  <dt className="font-display text-xl">{item.name}</dt>
                  <dd className="mt-3">
                    <span className="text-muted block text-sm">Agenda</span>
                    {item.books}
                  </dd>
                  <dd className="mt-3">
                    <span className="text-muted block text-sm">Responde sobre</span>
                    {item.answers}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section className="border-line border-t">
          <div className="mx-auto max-w-7xl px-4 py-20 sm:px-8 lg:py-28">
            <Title>O caminho de uma mensagem</Title>
            <ol className="mt-10 grid gap-8 lg:grid-cols-5 lg:gap-6">
              {STEPS.map((step) => (
                <li
                  key={step.title}
                  className="border-line relative border-l pl-5 lg:border-t lg:border-l-0 lg:pt-6 lg:pl-0"
                >
                  <span
                    aria-hidden
                    className="bg-ink absolute top-1.5 -left-1 size-2 rounded-full lg:-top-1 lg:left-0"
                  />
                  <h3 className="font-semibold">{step.title}</h3>
                  <p className="text-muted mt-1 text-[0.9375rem]">{step.text}</p>
                </li>
              ))}
            </ol>
            <p className="mt-12 max-w-2xl">
              Feito com {TOOLS}, usando só planos gratuitos. O{" "}
              <Out href={GITHUB}>código no GitHub</Out> traz o motivo de cada decisão.
            </p>
          </div>
        </section>
      </main>
      <Footer />
    </div>
  );
}

/** No celular o chat fica abaixo das sugestões, e a resposta chegaria fora da tela. */
function showChat() {
  const demo = document.getElementById("conversa");
  if (demo && demo.getBoundingClientRect().top > window.innerHeight / 2) {
    demo.scrollIntoView({ block: "start" });
  }
}

function Header() {
  return (
    <header className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-5 text-sm sm:px-8">
      <p className="font-semibold">Assistente de atendimento</p>
      <nav aria-label="Links do projeto" className="flex gap-5">
        <Out href={GITHUB}>Código</Out>
        <Out href={LINKEDIN}>LinkedIn</Out>
      </nav>
    </header>
  );
}

/** O chat de verdade, com a marca do negócio de exemplo. */
function Demo({ chat }: { chat: ReturnType<typeof useChat> }) {
  const brand = useBrand();
  return (
    <section id="conversa" aria-label="Chat de demonstração" style={BRANDED}>
      <div className="border-line bg-ground flex h-[38rem] max-h-[85dvh] flex-col overflow-hidden rounded-xl border shadow-2xl shadow-black">
        <div className="border-line bg-surface flex items-center gap-3 border-b px-4 py-3">
          <Logo className="size-9" />
          <div className="min-w-0">
            <p className="font-display truncate">{brand.data?.name ?? "Atendimento"}</p>
            <p className="text-muted text-xs">
              {chat.state.data?.with_human ? "Você está com um atendente" : "Negócio fictício"}
            </p>
          </div>
        </div>
        <Conversation chat={chat} />
      </div>
      <p className="text-muted mt-3 text-xs">
        Não escreva informações pessoais: as mensagens passam por serviços gratuitos de IA.
      </p>
    </section>
  );
}

/** Uma faixa clara no meio da página escura: é a parte que diferencia o projeto. */
function Checks() {
  return (
    <section className="bg-ink text-ground">
      <div className="mx-auto grid max-w-7xl gap-12 px-4 py-20 sm:px-8 lg:grid-cols-2 lg:gap-16 lg:py-28">
        <div>
          <Title>Pedir para a IA não errar não basta</Title>
          <p className="mt-5 max-w-xl text-lg">
            Em um teste, no dia 29 de dezembro, alguém perguntou se a academia abria amanhã. O bot
            respondeu com o horário do dia 31. A frase era convincente e estava errada.
          </p>
          <p className="mt-4 max-w-xl text-lg">
            Desde então, o código compara cada data com o calendário, do mesmo jeito que já
            comparava preços e horários com os documentos. Se a IA insistir no erro, o cliente
            recebe um “não encontrei com segurança”, e não um palpite.
          </p>
          <p className="mt-10 flex items-end gap-4">
            <span className="font-display text-6xl sm:text-7xl">81 de 82</span>
          </p>
          <p className="mt-2 max-w-md">
            conversas de teste certas, com a IA de verdade, em 31/12/2026.{" "}
            <Out href={`${GITHUB}#o-quanto-o-bot-acerta`}>Veja como foi medido</Out>.
          </p>
        </div>

        <ol className="space-y-6 self-center">
          <Example label="O cliente pergunta">Vai abrir amanhã?</Example>
          <Example label="A IA escreve" note="Barrada: amanhã é quarta-feira, 30/12">
            <s>Amanhã, dia 31 de dezembro, abre às 5h e fecha às 13h.</s>
          </Example>
          <Example label="O cliente recebe">
            Sim, amanhã, quarta-feira, 30/12, abre às 5h e fecha às 23h.
          </Example>
        </ol>
      </div>
    </section>
  );
}

function Example({ label, note, children }: { label: string; note?: string; children: ReactNode }) {
  return (
    <li>
      <p className="text-sm">{label}</p>
      <p className="border-ground/25 mt-1.5 rounded-lg border bg-white px-4 py-3 text-lg">
        {children}
      </p>
      {note && <p className="mt-1.5 text-sm font-semibold text-[#a3260b]">{note}</p>}
    </li>
  );
}

function Footer() {
  return (
    <footer className="border-line border-t">
      <div className="mx-auto grid max-w-7xl gap-8 px-4 py-12 text-sm sm:px-8 md:grid-cols-2">
        <div>
          <p>Projeto de Arthur da Fonte de Oliveira</p>
          <p className="mt-2 flex gap-5">
            <Out href={LINKEDIN}>LinkedIn</Out>
            <Out href={GITHUB}>GitHub</Out>
          </p>
        </div>
        <p className="text-muted max-w-prose">
          Demonstração com negócio e dados fictícios. As conversas são apagadas depois de 7 dias. O
          WhatsApp funciona em ambiente de testes: para uso real, a Meta exige uma empresa
          verificada.
        </p>
      </div>
    </footer>
  );
}

function Title({ children }: { children: ReactNode }) {
  return <h2 className="font-display max-w-3xl text-3xl text-balance sm:text-5xl">{children}</h2>;
}

function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="underline decoration-1 underline-offset-4 hover:decoration-2"
    >
      {children}
    </a>
  );
}
