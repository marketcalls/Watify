import { describe, expect, it } from "vitest";
import { friendlyError } from "./friendlyError";

describe("friendlyError", () => {
  it("rewrites known codes", () => {
    expect(friendlyError("send_timeout: no answer from WhatsApp in 30s")).toMatch(/did not answer/);
    expect(friendlyError("wa_not_ready:disconnected")).toMatch(/not connected/);
    expect(friendlyError("interrupted: backend stopped before this message was confirmed sent")).toMatch(/may or may not/);
    expect(friendlyError("not on whatsapp")).toBe("This number is not on WhatsApp.");
    expect(friendlyError("no_consent")).toMatch(/no consent record/);
    expect(friendlyError("opted_out")).toMatch(/do-not-message/);
  });
  it("passes unknown text through and handles empty", () => {
    expect(friendlyError("something odd")).toBe("something odd");
    expect(friendlyError(null)).toBe("");
  });
});
