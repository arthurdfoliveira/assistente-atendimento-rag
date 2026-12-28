import { expect, test } from "vitest";

import { channelName, shortMoment } from "./format";

test("mostra a hora de hoje e a data dos outros dias", () => {
  const now = new Date(2027, 0, 4, 18, 0);

  expect(shortMoment(new Date(2027, 0, 4, 9, 5).toISOString(), now)).toBe("09:05");
  expect(shortMoment(new Date(2027, 0, 3, 9, 5).toISOString(), now)).toBe("03/01");
});

test("canal desconhecido aparece com o próprio nome", () => {
  expect(channelName("telegram")).toBe("Telegram");
  expect(channelName("sms")).toBe("sms");
});
