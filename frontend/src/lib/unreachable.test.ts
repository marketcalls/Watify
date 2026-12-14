import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, UNREACHABLE, auth, isUnreachable } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("server not reachable", () => {
  it("turns a failed fetch into a readable error, not 'Failed to fetch'", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = await auth.me().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(isUnreachable(err)).toBe(true);
    expect(err.message).toBe(UNREACHABLE);
    expect(err.message).not.toMatch(/failed to fetch/i);
  });

  it("does not call a normal 401 'unreachable'", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 401 })));
    const err = await auth.me().catch((e) => e);
    expect(isUnreachable(err)).toBe(false);
  });
});
