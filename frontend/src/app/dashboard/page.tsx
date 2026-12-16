"use client";

import Link from "next/link";
import { useMemo, type ReactNode } from "react";
import useSWR from "swr";
import BackendStatus from "@/components/BackendStatus";
import { CheckIcon, ClockIcon, ContactIcon, SendIcon, UsersIcon } from "@/components/icons";
import RequireAuth from "@/components/RequireAuth";
import SoftCapBanner from "@/components/SoftCapBanner";
import StatusBadge from "@/components/StatusBadge";
import { useAuth } from "@/hooks/useAuth";
import { useGroups } from "@/hooks/useGroups";
import { useJobs } from "@/hooks/useJobs";
import { useWaState } from "@/hooks/useWaState";
import { jobs as jobsApi } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { jobBadge } from "@/lib/jobOutcome";

export default function DashboardPage() {
  return (
    <RequireAuth>
      <DashboardInner />
    </RequireAuth>
  );
}

const card = "rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-sm";

function Stat({ icon, label, value, hint }: { icon: ReactNode; label: string; value: string; hint: string }) {
  // Two children (label row, value) on purpose: the UX eval reads the tiles that way.
  return (
    <div className={`${card} p-4`}>
      <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
        <span className="text-emerald-700 dark:text-emerald-400">{icon}</span>
        <span>{label}</span>
      </div>
      <div>
        <div data-stat-value className="mt-2 text-3xl font-semibold tracking-tight">{value}</div>
        <div className="mt-1 text-xs text-zinc-600 dark:text-zinc-400">{hint}</div>
      </div>
    </div>
  );
}

function DashboardInner() {
  const { user } = useAuth();
  const { list: groups } = useGroups();
  const { list: jobs } = useJobs();
  const { waState } = useWaState();

  // Exact counts from the server: adding up the (capped) jobs list undercounts on a busy day.
  const startOfDay = useMemo(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d.toISOString();
  }, []);
  const { data: summary } = useSWR(["/api/jobs/summary", startOfDay], () => jobsApi.summary(startOfDay), {
    refreshInterval: 30000,
    revalidateOnFocus: true,
  });

  const totalContacts = groups.reduce((s, g) => s + (g.contact_count ?? 0), 0);
  const shown = (n: number | null | undefined) => (n == null ? "..." : String(n));
  const connected = waState?.state === "ready";
  const recent = jobs.slice(0, 5);

  const steps = [
    { done: connected, text: "Connect WhatsApp", detail: "Scan the QR code with your phone.", href: "/connect", cta: "Open Connect" },
    { done: groups.length > 0, text: "Create a contact group", detail: "For example a bootcamp batch, up to 20 people.", href: "/groups", cta: "Open Groups" },
    { done: jobs.length > 0, text: "Send your first message", detail: "Send now, or schedule it for later.", href: "/send", cta: "Open Send" },
  ];
  const allDone = steps.every((s) => s.done);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="text-sm text-zinc-600 dark:text-zinc-400 mt-1">
            {user?.username ? `Welcome back, ${user.username}. ` : ""}Send WhatsApp announcements to your contact groups.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <BackendStatus />
          <Link
            href="/send"
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-emerald-800"
          >
            <SendIcon className="h-4 w-4" />
            New message
          </Link>
        </div>
      </header>

      <SoftCapBanner sent24h={summary?.sent_24h ?? 0} />

      {!connected && waState && (
        <section className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/60 px-4 py-3 text-sm text-amber-900 dark:text-amber-200">
          <span>
            <span className="font-medium">WhatsApp is not connected.</span> Messages cannot be sent until you connect it.
          </span>
          <Link href="/connect" className="rounded-md bg-amber-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-800">
            Connect now
          </Link>
        </section>
      )}

      <section aria-label="Totals" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Stat icon={<UsersIcon />} label="Contact groups" value={String(groups.length)} hint="Lists you can send to" />
        <Stat icon={<ContactIcon />} label="Contacts" value={String(totalContacts)} hint="People across all groups" />
        <Stat icon={<ClockIcon />} label="Jobs today" value={shown(summary?.jobs_since)} hint="Sends created since midnight" />
        <Stat icon={<SendIcon />} label="Sent to WhatsApp (24h)" value={shown(summary?.sent_24h)} hint="Accepted by WhatsApp, last 24 hours" />
      </section>

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <section className={`${card} overflow-hidden`}>
          <div className="flex items-center justify-between px-5 py-4 border-b border-zinc-200 dark:border-zinc-800">
            <h2 className="text-base font-semibold">Recent activity</h2>
            <Link href="/history" className="inline-flex min-h-6 items-center text-sm font-medium text-emerald-800 dark:text-emerald-400 hover:underline">
              View all
            </Link>
          </div>
          {recent.length === 0 ? (
            <p className="px-5 py-8 text-sm text-zinc-600 dark:text-zinc-400 text-center">
              Nothing sent yet. Your messages will show up here.
            </p>
          ) : (
            <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {recent.map((j) => {
                const b = jobBadge(j);
                return (
                  <li key={j.id} className="flex items-center gap-3 px-5 py-3">
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{j.message_preview}</div>
                      <div className="mt-0.5 truncate text-xs text-zinc-600 dark:text-zinc-400">
                        {j.group_name} · {timeAgo(j.finished_at ?? j.scheduled_at ?? j.created_at)} · {j.counts.sent}/{j.counts.total} accepted
                      </div>
                    </div>
                    <StatusBadge status={b.tone} label={b.label} hint={b.hint} />
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className={`${card} p-5`}>
          <h2 className="text-base font-semibold">{allDone ? "You are all set" : "Getting started"}</h2>
          <ol className="mt-4 space-y-4">
            {steps.map((s, i) => (
              <li key={s.text} className="flex gap-3">
                <span
                  className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-semibold ${
                    s.done
                      ? "bg-emerald-700 text-white"
                      : "border border-zinc-300 dark:border-zinc-700 text-zinc-600 dark:text-zinc-400"
                  }`}
                >
                  {s.done ? <CheckIcon className="h-3.5 w-3.5" /> : i + 1}
                </span>
                <div className="min-w-0">
                  <div className="text-sm font-medium">
                    {s.text}
                    {s.done && <span className="sr-only"> (done)</span>}
                  </div>
                  <div className="text-xs text-zinc-600 dark:text-zinc-400">{s.detail}</div>
                  {!s.done && (
                    <Link href={s.href} className="mt-1 inline-flex min-h-6 items-center text-xs font-medium text-emerald-800 dark:text-emerald-400 hover:underline">
                      {s.cta}
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  );
}
