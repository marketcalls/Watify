import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "./api";

function reply(status: number, body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } })),
  );
}

async function failure(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    return e as ApiError;
  }
  throw new Error("expected the call to fail");
}

describe("API errors shown to people", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("shows the plain sentence for 503 database_busy, not the code", async () => {
    reply(503, { error: "database_busy", detail: "The database is busy. Try again in a few seconds." });
    const e = await failure(api.post("/api/groups", { name: "x" }));
    expect(e).toBeInstanceOf(ApiError);
    expect(e.message).toBe("The database is busy. Try again in a few seconds.");
    expect(e.status).toBe(503);
  });

  it("falls back to a friendly sentence when a 503 has no detail", async () => {
    reply(503, { error: "storage_unavailable" });
    const e = await failure(api.get("/api/groups"));
    expect(e.message).toMatch(/try again/i);
    expect(e.message).not.toMatch(/storage_unavailable/);
  });

  it("keeps the error code for other statuses (pages map those themselves)", async () => {
    reply(409, { error: "group_exists", detail: "x" });
    const e = await failure(api.post("/api/groups", { name: "x" }));
    expect(e.message).toBe("group_exists");
  });
});
