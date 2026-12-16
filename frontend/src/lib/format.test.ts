import { describe, expect, it } from "vitest";
import { formatPhone, initials, timeAgo } from "./format";

describe("formatPhone", () => {
  it("groups Indian numbers", () => {
    expect(formatPhone("919876543210")).toBe("+91 98765 43210");
    expect(formatPhone("+919876543210")).toBe("+91 98765 43210");
  });
  it("handles other countries and junk", () => {
    expect(formatPhone("14155552671")).toBe("+1 41555 52671");
    expect(formatPhone("")).toBe("");
    expect(formatPhone("123")).toBe("123");
  });
});

describe("timeAgo", () => {
  const now = new Date("2026-12-14T12:00:00Z").getTime();
  it("speaks in people terms", () => {
    expect(timeAgo("2026-12-14T11:59:50Z", now)).toBe("just now");
    expect(timeAgo("2026-12-14T11:55:00Z", now)).toBe("5 mins ago");
    expect(timeAgo("2026-12-14T09:00:00Z", now)).toBe("3 hours ago");
    expect(timeAgo("2026-12-13T09:00:00Z", now)).toBe("yesterday");
    expect(timeAgo("2026-12-10T12:00:00Z", now)).toBe("4 days ago");
    expect(timeAgo("2026-12-16T12:00:00Z", now)).toBe("in 2 days");
  });
  it("handles empty and invalid", () => {
    expect(timeAgo(null, now)).toBe("");
    expect(timeAgo("nope", now)).toBe("");
  });
});

describe("initials", () => {
  it("takes first and last", () => {
    expect(initials("Asha Raman")).toBe("AR");
    expect(initials("Deepak 🚀")).toBe("D");
    expect(initials("Chitra Venkataraman-Subramanian")).toBe("CV");
    expect(initials("")).toBe("?");
  });
});
