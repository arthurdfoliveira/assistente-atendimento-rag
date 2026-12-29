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

export function clock(iso: string): string {
  return time.format(new Date(iso));
}

export function fullMoment(iso: string): string {
  return full.format(new Date(iso));
}

/** Há quanto tempo, na maior unidade: "menos de 1 min", "5 min", "2 h", "3 dias". */
export function elapsed(iso: string, now = new Date()): string {
  const minutes = Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "menos de 1 min";
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "1 dia" : `${days} dias`;
}

/** O horário no fuso do negócio, e não no do computador de quem olha. */
export function clockIn(iso: string, timeZone: string): string {
  return new Date(iso).toLocaleTimeString("pt-BR", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function dayIn(iso: string, timeZone: string): string {
  return new Date(iso).toLocaleDateString("pt-BR", {
    timeZone,
    weekday: "long",
    day: "2-digit",
    month: "2-digit",
  });
}
