"use client";

import Link from "next/link";
import { useAuth } from "@/hooks/useAuth";
import { useWaState } from "@/hooks/useWaState";
import { bannerFor } from "@/lib/waBanner";

function Inner() {
  const { waState } = useWaState();
  const b = bannerFor(waState);
  if (!b) return null;
  const tone =
    b.tone === "error"
      ? "border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-200"
      : "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200";
  return (
    <div role="alert" className={`border-b px-4 py-2 text-sm ${tone}`}>
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2">
        <span>{b.text}</span>
        {b.cta && (
          <Link href={b.cta.href} className="font-medium underline">
            {b.cta.label}
          </Link>
        )}
      </div>
    </div>
  );
}

// Shown on every page, but only to a signed-in owner (the state call needs a login).
export default function ConnectionBanner() {
  const { user } = useAuth();
  return user ? <Inner /> : null;
}
