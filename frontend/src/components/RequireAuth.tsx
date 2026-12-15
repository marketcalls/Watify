"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/hooks/useAuth";

// TKT-0029: client-side route guard. The spec prefers a server-side
// route-group with cookie-aware redirect; the client guard is the
// approved interim ship. Each authed page wraps its body in this.
//
// Why useEffect for the redirect: calling router.replace during
// render triggers a "set state during render" warning in React.
// We render the skeleton on the not-authed branch so the page body
// never flashes; the effect fires the redirect on the next tick.
export default function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, isLoading, unreachable, refresh } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!isLoading && !user && !unreachable) {
      const next = encodeURIComponent(pathname || "/dashboard");
      router.replace(`/login?next=${next}`);
    }
  }, [isLoading, user, unreachable, pathname, router]);

  if (!user && unreachable) {
    return (
      <div role="alert" className="max-w-xl rounded-xl border border-amber-200 bg-amber-50 p-5 text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200">
        <h1 className="text-lg font-semibold">Cannot reach the Watify server</h1>
        <p className="mt-1 text-sm">
          It may be stopped or restarting. This page keeps trying every few seconds and will carry on by
          itself once the server is back. You are not signed out.
        </p>
        <button type="button" onClick={() => void refresh()} className="mt-3 rounded-md bg-amber-800 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-900">
          Try again now
        </button>
      </div>
    );
  }

  if (isLoading || !user) {
    return <div className="text-sm text-zinc-600 dark:text-zinc-400">Loading...</div>;
  }

  return <>{children}</>;
}
