import { describe, expect, it } from "vitest";
import type { WaState } from "@/lib/api";
import { friendlyError } from "@/lib/friendlyError";
import { bannerFor } from "@/lib/waBanner";

const base: WaState = { state: "ready", qr_data_url: null, pair_code: null, owner_phone: null, last_error: null, last_event_at: null };

describe("connection banner", () => {
  it("is hidden when all is well, and before the state loads", () => {
    expect(bannerFor(base)).toBeNull();
    expect(bannerFor(undefined)).toBeNull();
  });
  it("warns while a dropped link is being recovered", () => {
    const b = bannerFor({ ...base, state: "disconnected", problem_code: "link_lost", link_lost: true });
    expect(b?.tone).toBe("warn");
    expect(b?.cta?.href).toBe("/connect");
  });
  it("is an error when WhatsApp needs a new QR", () => {
    expect(bannerFor({ ...base, state: "pairing", problem_code: "relink_needed", link_lost: true })?.tone).toBe("error");
  });
  it("is hidden after a manual disconnect (no problem code)", () => {
    expect(bannerFor({ ...base, state: "disconnected", problem_code: null, link_lost: false })).toBeNull();
  });
  it("explains the new send errors", () => {
    expect(friendlyError("wa_not_ready:relink_needed")).toMatch(/Scan a new QR/);
    expect(friendlyError("wa_not_ready:manual_disconnect")).toMatch(/Press Connect/);
    expect(friendlyError("wa_not_ready:disconnected")).toMatch(/Reconnect/);
  });
});
