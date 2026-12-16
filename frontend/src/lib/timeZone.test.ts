import { describe, expect, it } from "vitest";
import { utcOffsetLabel } from "./timeZone";

describe("utcOffsetLabel", () => {
  it("formats the offset from getTimezoneOffset (minutes, sign inverted)", () => {
    const d = new Date("2026-12-12T00:00:00Z");
    for (const [offset, want] of [
      [-330, "UTC+05:30"],
      [0, "UTC+00:00"],
      [300, "UTC-05:00"],
      [-345, "UTC+05:45"],
    ] as const) {
      d.getTimezoneOffset = () => offset;
      expect(utcOffsetLabel(d)).toBe(want);
    }
  });
});
