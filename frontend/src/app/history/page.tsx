"use client";

import Link from "next/link";
import { useState } from "react";
import EmptyState from "@/components/EmptyState";
import JobRow from "@/components/history/JobRow";
import RequireAuth from "@/components/RequireAuth";
import { useJobs } from "@/hooks/useJobs";
import type { SendJobRead } from "@/lib/api";

type Filter = "all" | "attention" | "waiting" | "done";
const WAITING = ["scheduled", "pending", "running", "awaiting_approval"];
const DONE = ["completed", "failed", "cancelled", "missed"];
const matches: Record<Filter, (j: SendJobRead) => boolean> = {
  all: () => true,
  attention: (j) => j.status === "awaiting_approval" || (j.counts?.failed ?? 0) > 0 || (j.counts?.unconfirmed ?? 0) > 0,
  waiting: (j) => WAITING.includes(j.status),
  done: (j) => DONE.includes(j.status),
};
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "attention", label: "Needs attention" },
  { id: "waiting", label: "Waiting" },
  { id: "done", label: "Finished" },
];

export default function HistoryPage() {
  return (
    <RequireAuth>
      <HistoryInner />
    </RequireAuth>
  );
}

function HistoryInner() {
  const { list: all, isLoading, cancelJob, decide, resend } = useJobs();
  const [filter, setFilter] = useState<Filter>("all");
  const list = all.filter(matches[filter]);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Send History</h1>
          <p className="text-sm text-zinc-600 dark:text-zinc-400 mt-1">
            Recent send jobs and per-recipient results. "Sent" means WhatsApp accepted the message;
            delivery to the phone is not confirmed (a switched-off phone receives it later).
            "Unconfirmed" means WhatsApp gave no answer, so the message may or may not have arrived.
          </p>
        </div>
        <Link
          href="/send"
          className="rounded-md bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800"
        >
          New send
        </Link>
      </header>

      {all.length > 0 && (
        /* biome-ignore lint/a11y/useSemanticElements: a row of toggle chips; a fieldset would add a border and padding */
        <div role="group" aria-label="Filter jobs" className="flex flex-wrap gap-2">
          {FILTERS.map((f) => {
            const n = all.filter(matches[f.id]).length;
            const on = filter === f.id;
            return (
              <button
                key={f.id}
                type="button"
                aria-pressed={on}
                onClick={() => setFilter(f.id)}
                className={`rounded-full border px-3 py-1 text-sm font-medium transition ${
                  on
                    ? "border-emerald-700 bg-emerald-700 text-white"
                    : "border-zinc-300 dark:border-zinc-700 text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                }`}
              >
                {f.label} <span className={on ? "opacity-90" : "text-zinc-600 dark:text-zinc-400"}>{n}</span>
              </button>
            );
          })}
        </div>
      )}

      {isLoading && all.length === 0 ? (
        <EmptyState title="Loading send history..." />
      ) : all.length > 0 && list.length === 0 ? (
        <EmptyState title="Nothing in this view" body="Try another filter above." />
      ) : list.length === 0 ? (
        <EmptyState
          title="No jobs yet"
          body="Compose your first message to send it to a contact group."
          cta={
            <Link
              href="/send"
              className="inline-flex rounded-md bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800"
            >
              Go to Send
            </Link>
          }
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900">
          <table className="w-full text-sm max-sm:block">
            <thead className="max-sm:sr-only bg-zinc-50 dark:bg-zinc-950 text-left text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
              <tr>
                <th className="px-3 py-2 w-16">Job</th>
                <th className="px-3 py-2 w-40">Group</th>
                <th className="px-3 py-2">Message</th>
                <th className="px-3 py-2 w-28">Status</th>
                <th className="px-3 py-2 w-36">Progress</th>
                <th className="px-3 py-2 w-32 text-right">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody className="max-sm:block">
              {list.map((j) => (
                <JobRow key={j.id} job={j} onCancel={cancelJob} onDecide={decide} onResend={resend} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
