"use client";

import Link from "next/link";
import { useWaState } from "@/hooks/useWaState";

const TEXT: Record<string, string> = {
  ready: "WhatsApp connected",
  pairing: "Pairing...",
  disconnected: "WhatsApp not connected",
  error: "WhatsApp error",
};

/** Always-visible connection status in the top bar; a click opens Connect. */
export default function WaPill() {
  const { waState } = useWaState();
  const phase = waState?.state ?? "disconnected";
  const ok = phase === "ready";
  const dot = ok ? "bg-emerald-500" : phase === "pairing" ? "bg-amber-500" : "bg-rose-500";
  return (
    <Link
      href="/connect"
      className="hidden sm:inline-flex items-center gap-2 rounded-full border border-zinc-200 dark:border-zinc-800 px-2.5 lg:px-3 py-1 text-xs font-medium text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-900"
    >
      <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden />
      <span className="sr-only lg:not-sr-only">{waState ? (TEXT[phase] ?? phase) : "Checking WhatsApp..."}</span>
    </Link>
  );
}
