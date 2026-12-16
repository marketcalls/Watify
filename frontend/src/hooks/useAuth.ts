"use client";

import useSWR from "swr";
import { ApiError, auth, isUnreachable, type MeResponse } from "@/lib/api";

const KEY = "/api/auth/me";

export function useAuth() {
  const { data, error, isLoading, mutate } = useSWR<MeResponse | null>(
    KEY,
    async () => {
      try {
        return await auth.me();
      } catch (e) {
        // TKT-0026: 401 means "no session", not an error worth
        // retrying. Resolve to null so the consumer can render the
        // logged-out branch without entering an SWR retry loop.
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    {
      revalidateOnFocus: true,
      dedupingInterval: 60_000,
      // A 401 resolves to null above, so only real failures land here. If the server simply does not
      // answer (stopped, restarting), keep asking every 5 seconds; never treat that as being signed out.
      shouldRetryOnError: true,
      onErrorRetry: (err, _key, _cfg, revalidate) => {
        if (isUnreachable(err)) setTimeout(() => void revalidate(), 5000);
      },
    }
  );

  async function logout() {
    try {
      await auth.logout();
    } catch {
      // best-effort: backend clears cookies on the response anyway.
    }
    await mutate(null, { revalidate: false });
  }

  return {
    user: data ?? null,
    isLoading,
    isError: Boolean(error),
    unreachable: isUnreachable(error),
    logout,
    refresh: () => mutate(),
  };
}
