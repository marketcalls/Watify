import { describe, expect, it } from "vitest";
import { jobBadge, resendSummary } from "@/lib/jobOutcome";

describe("jobBadge", () => {
  it("does not call a partly accepted job plain failed", () => {
    const b = jobBadge({ status: "failed", outcome: "partly_accepted" });
    expect(b.label).toBe("partly sent");
    expect(b.hint).toMatch(/others failed/);
  });
  it("keeps unknown results apart from failures", () => {
    expect(jobBadge({ status: "failed", outcome: "unconfirmed" }).label).toBe("unconfirmed");
    expect(jobBadge({ status: "failed", outcome: "none_accepted" }).label).toBe("failed");
  });
  it("falls back to the status for older replies and unfinished jobs", () => {
    expect(jobBadge({ status: "running" }).label).toBe("running");
    expect(jobBadge({ status: "completed", outcome: "all_accepted" }).label).toBe("completed");
  });
});

describe("resendSummary", () => {
  it("counts only the people it will reach", () => {
    expect(resendSummary(2, 3, false)).toContain("2 people");
    expect(resendSummary(2, 3, true)).toContain("5 people");
    expect(resendSummary(1, 0, false)).toContain("1 person.");
  });
});
