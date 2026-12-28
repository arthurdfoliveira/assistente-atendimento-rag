const time = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" });
const day = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit" });
const full = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });

const CHANNELS: Record<string, string> = {
  telegram: "Telegram",
  whatsapp: "WhatsApp",
  web: "Chat do site",
};

export function channelName(channel: string): string {
  return CHANNELS[channel] ?? channel;
}

/** Hora se for hoje, data se for antes: o que importa em uma lista de conversas. */
export function shortMoment(iso: string, now = new Date()): string {
  const date = new Date(iso);
  return date.toDateString() === now.toDateString() ? time.format(date) : day.format(date);
}

export function fullMoment(iso: string): string {
  return full.format(new Date(iso));
}
