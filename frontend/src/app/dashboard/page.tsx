"use client";

import { useMemo } from "react";
import useSWR from "swr";
import BackendStatus from "@/components/BackendStatus";
import RequireAuth from "@/components/RequireAuth";
import SoftCapBanner from "@/components/SoftCapBanner";
import WhatsAppTile from "@/components/WhatsAppTile";
import { useGroups } from "@/hooks/useGroups";
import { jobs as jobsApi } from "@/lib/api";

export default function DashboardPage() {
  return (
    <RequireAuth>
      <DashboardInner />
    </RequireAuth>
  );
}

function DashboardInner() {
  const { list: groups } = useGroups();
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

  const { stats, sent24h } = useMemo(() => {
    const totalContacts = groups.reduce((s, g) => s + (g.contact_count ?? 0), 0);
    const shown = (n: number | null | undefined) => (n == null ? "..." : String(n));
    return {
      sent24h: summary?.sent_24h ?? 0,
      stats: [
        { label: "Contact groups", value: String(groups.length) },
        { label: "Contacts", value: String(totalContacts) },
        { label: "Jobs today", value: shown(summary?.jobs_since) },
        { label: "Sent to WhatsApp (24h)", value: shown(summary?.sent_24h) },
      ],
    };
  }, [groups, summary]);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="text-sm text-zinc-600 dark:text-zinc-400 mt-1">
            Send WhatsApp announcements to your contact groups.
          </p>
        </div>
        <BackendStatus />
      </header>

      <SoftCapBanner sent24h={sent24h} />

      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <WhatsAppTile />
        {stats.map((s) => (
          <div
            key={s.label}
            className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4"
          >
            <div className="text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">{s.label}</div>
            <div className="mt-1 text-lg font-medium">{s.value}</div>
          </div>
        ))}
      </section>

      <section className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-6">
        <h2 className="text-base font-semibold">Getting started</h2>
        <ol className="mt-3 list-decimal pl-5 text-sm space-y-1 text-zinc-700 dark:text-zinc-300">
          <li>Open Connect and scan the QR with WhatsApp on your phone.</li>
          <li>Create a contact group (for example, a bootcamp batch), up to 20 people.</li>
          <li>Compose a message on Send and dispatch immediately or schedule it.</li>
        </ol>
      </section>
    </div>
  );
}
