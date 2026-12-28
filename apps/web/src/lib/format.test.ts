import { expect, test } from "vitest";

import { channelName, clockIn, dayIn, elapsed, shortMoment } from "./format";

test("mostra a hora de hoje e a data dos outros dias", () => {
  const now = new Date(2027, 0, 4, 18, 0);

  expect(shortMoment(new Date(2027, 0, 4, 9, 5).toISOString(), now)).toBe("09:05");
  expect(shortMoment(new Date(2027, 0, 3, 9, 5).toISOString(), now)).toBe("03/01");
});

test("canal desconhecido aparece com o próprio nome", () => {
  expect(channelName("telegram")).toBe("Telegram");
  expect(channelName("sms")).toBe("sms");
});

test.each([
  [20, "menos de 1 min"],
  [5 * 60, "5 min"],
  [119 * 60, "1 h"],
  [30 * 3600, "1 dia"],
  [80 * 3600, "3 dias"],
])("%i segundos viram %s", (seconds, expected) => {
  const now = new Date("2027-01-04T12:00:00Z");
  const then = new Date(now.getTime() - seconds * 1000).toISOString();

  expect(elapsed(then, now)).toBe(expected);
});

test("a agenda usa o fuso do negócio, mesmo quando muda o dia", () => {
  const iso = "2027-01-05T01:30:00Z";

  expect(clockIn(iso, "America/Sao_Paulo")).toBe("22:30");
  expect(dayIn(iso, "America/Sao_Paulo")).toBe("segunda-feira, 04/01");
});
