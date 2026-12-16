import { afterEach, describe, expect, it, vi } from "vitest";
import { mutate } from "swr";
import { apiFetch } from "@/lib/api";

vi.mock("swr", () => ({ mutate: vi.fn() }));

function respond(status: number) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ error: "unauthorized" }), { status, headers: { "content-type": "application/json" } }))
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("expired sign-in", () => {
  it("clears the cached user on a 401 from a normal call", async () => {
    respond(401);
    await expect(apiFetch("/api/groups")).rejects.toMatchObject({ status: 401 });
    expect(mutate).toHaveBeenCalledWith("/api/auth/me", null, { revalidate: false });
  });

  it("does not on a failed login (a wrong password is also 401)", async () => {
    respond(401);
    await expect(apiFetch("/api/auth/login", { method: "POST" })).rejects.toMatchObject({ status: 401 });
    expect(mutate).not.toHaveBeenCalled();
  });

  it("does not on other errors", async () => {
    respond(409);
    await expect(apiFetch("/api/groups")).rejects.toMatchObject({ status: 409 });
    expect(mutate).not.toHaveBeenCalled();
  });
});
