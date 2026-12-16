"use client";

import { useState } from "react";
import ConfirmDialog from "@/components/ConfirmDialog";
import StatusBadge from "@/components/StatusBadge";
import { useJobDetail } from "@/hooks/useJobs";
import type { JobStatus, SendJobRead } from "@/lib/api";
import { friendlyError } from "@/lib/friendlyError";
import { jobBadge, resendSummary } from "@/lib/jobOutcome";
import { toast } from "@/components/Toaster";

const ACTIVE: JobStatus[] = ["pending", "scheduled", "running", "awaiting_approval"];

function fmt(d: string | null): string {
  if (!d) return "-";
  try {
    return new Date(d).toLocaleString();
  } catch {
    return d;
  }
}

export default function JobRow({
  job,
  onCancel,
  onDecide,
  onResend,
}: {
  job: SendJobRead;
  onCancel: (id: number) => Promise<void>;
  onDecide?: (id: number, approve: boolean) => Promise<void>;
  onResend?: (id: number, includeUnconfirmed: boolean) => Promise<void>;
}) {
  const [confirmResend, setConfirmResend] = useState(false);
  const [resending, setResending] = useState(false);
  const [alsoUnconfirmed, setAlsoUnconfirmed] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const decide = async (approve: boolean) => {
    if (!onDecide) return;
    setDeciding(true);
    try {
      await onDecide(job.id, approve);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not do that");
    } finally {
      setDeciding(false);
    }
  };
  const [open, setOpen] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const { detail } = useJobDetail(open ? job.id : null);

  // TKT-0022: when the drawer is open, drive the row counter from the
  // detail cache so the "1/2" pill and the attempts table never diverge.
  // When closed, fall back to the row-level counts from /api/jobs.
  const counts = (open && detail?.counts) || job.counts;

  const canCancel = ACTIVE.includes(job.status);
  const when =
    job.status === "scheduled"
      ? `scheduled ${fmt(job.scheduled_at)}`
      : job.finished_at
        ? `finished ${fmt(job.finished_at)}`
        : job.started_at
          ? `started ${fmt(job.started_at)}`
          : `created ${fmt(job.created_at)}`;

  return (
    <>
      <tr className="border-t border-zinc-200 dark:border-zinc-800 max-sm:block max-sm:p-3">
        <td className="px-3 py-2 align-top font-mono text-xs max-sm:inline-block max-sm:px-0 max-sm:py-1 max-sm:mr-2">#{job.id}</td>
        <td className="px-3 py-2 align-top max-sm:inline-block max-sm:px-0 max-sm:py-1 max-sm:font-medium">
          {job.group_name}
          {job.group_deleted && (
            <span className="ml-1 text-xs text-zinc-600 dark:text-zinc-400" title="This group was deleted. The record of what was sent is kept.">
              (deleted)
            </span>
          )}
        </td>
        <td className="px-3 py-2 align-top max-sm:block max-sm:px-0 max-sm:py-1 max-sm:break-words">
          <div className="text-sm break-words">{job.message_preview}</div>
          <div className="text-xs text-zinc-600 dark:text-zinc-400 mt-0.5">
            {when}
            {job.api_key_name ? ` · asked for by key "${job.api_key_name}"` : ""}
            {job.resend_of ? ` · resend of #${job.resend_of}` : ""}
          </div>
          {job.status === "awaiting_approval" && (
            <div className="mt-1 text-xs text-violet-700 dark:text-violet-300">
              Waiting for you: {job.counts.total} people{job.scheduled_at ? `, to go ${fmt(job.scheduled_at)}` : ", to go as soon as you approve"}. Open details to check the message and the people.
            </div>
          )}
        </td>
        <td className="px-3 py-2 align-top max-sm:inline-block max-sm:px-0 max-sm:py-1 max-sm:mr-3">
          {(() => {
            const b = jobBadge(job);
            return <StatusBadge status={b.tone} label={b.label} hint={b.hint} />;
          })()}
        </td>
        <td
          className="px-3 py-2 align-top text-xs max-sm:inline-block max-sm:px-0 max-sm:py-1"
          title="Accepted by WhatsApp / total. Delivery is not confirmed."
        >
          <span className="sm:hidden text-zinc-600 dark:text-zinc-400">Sent: </span>
          <span className="text-emerald-700 dark:text-emerald-300">{counts.sent}</span>
          {" / "}
          {counts.total}
          {counts.failed > 0 && (
            <span className="text-rose-600 dark:text-rose-400"> ({counts.failed} failed)</span>
          )}
          {(counts.unconfirmed ?? 0) > 0 && (
            <span
              className="text-orange-700 dark:text-orange-400"
              title="No answer from WhatsApp: these may or may not have arrived."
            >
              {" "}
              ({counts.unconfirmed} unconfirmed)
            </span>
          )}
        </td>
        <td className="px-3 py-2 align-top text-right whitespace-nowrap max-sm:block max-sm:px-0 max-sm:py-1 max-sm:text-left">
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            className="text-xs text-zinc-600 dark:text-zinc-300 hover:underline mr-3"
          >
            {open ? "hide" : "details"}
          </button>
          {job.status === "awaiting_approval" && onDecide && (
            <>
              <button
                type="button"
                disabled={deciding}
                onClick={() => decide(true)}
                className="text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:underline mr-3 disabled:opacity-50"
              >
                approve
              </button>
              <button
                type="button"
                disabled={deciding}
                onClick={() => decide(false)}
                className="text-xs font-medium text-rose-600 dark:text-rose-400 hover:underline mr-3 disabled:opacity-50"
              >
                reject
              </button>
            </>
          )}
          {canCancel && job.status !== "awaiting_approval" && (
            <button
              type="button"
              onClick={() => setConfirmCancel(true)}
              className="text-xs text-rose-600 dark:text-rose-400 hover:underline"
            >
              cancel
            </button>
          )}
        </td>
      </tr>
      {open && (
        <tr className="border-t border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 max-sm:block">
          <td colSpan={6} className="px-3 py-3 max-sm:block max-sm:px-3">
            {!detail ? (
              <p className="text-xs text-zinc-600 dark:text-zinc-400">Loading attempts...</p>
            ) : (
              <div className="space-y-2">
                <div className="text-xs">
                  <span className="text-zinc-600 dark:text-zinc-400">Message: </span>
                  <span className="font-mono whitespace-pre-wrap">{detail.message}</span>
                </div>
                <div className="text-xs text-zinc-600 dark:text-zinc-400">
                  Per-recipient delay: {detail.min_delay_s}-{detail.max_delay_s}s
                </div>
                {onResend &&
                  (detail.resendable?.failed ?? 0) + (detail.resendable?.unconfirmed ?? 0) > 0 && (
                    <div>
                      <button
                        type="button"
                        onClick={() => {
                          setAlsoUnconfirmed(false);
                          setConfirmResend(true);
                        }}
                        className="rounded-md border border-zinc-300 px-2.5 py-1 text-xs font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                      >
                        Resend failed
                        {detail.resendable && detail.resendable.failed > 0
                          ? ` (${detail.resendable.failed})`
                          : ""}
                      </button>
                    </div>
                  )}
                <div className="overflow-x-auto">
                <table className="w-full text-xs mt-1">
                  <thead className="text-left text-zinc-600 dark:text-zinc-400">
                    <tr>
                      <th className="px-2 py-1">Contact</th>
                      <th className="px-2 py-1">Phone</th>
                      <th className="px-2 py-1">Status</th>
                      <th className="px-2 py-1">Sent at</th>
                      <th className="px-2 py-1">Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.attempts.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-2 py-2 text-zinc-600 dark:text-zinc-400">
                          No attempts yet.
                        </td>
                      </tr>
                    ) : (
                      detail.attempts.map((a) => (
                        <tr key={a.id} className="border-t border-zinc-200 dark:border-zinc-800">
                          <td className="px-2 py-1">
                            {a.contact_name === "(erased)" ? (
                              <span className="italic text-zinc-600 dark:text-zinc-400" title="This person asked for their data to be erased.">
                                (erased)
                              </span>
                            ) : (
                              a.contact_name
                            )}
                          </td>
                          <td className="px-2 py-1 font-mono">{a.contact_phone_redacted}</td>
                          <td className="px-2 py-1">
                            <StatusBadge status={a.status} />
                          </td>
                          <td className="px-2 py-1">{fmt(a.sent_at)}</td>
                          <td
                            className="px-2 py-1 text-rose-600 dark:text-rose-400"
                            title={a.error ?? undefined}
                          >
                            {friendlyError(a.error)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
                </div>
              </div>
            )}
          </td>
        </tr>
      )}
      <ConfirmDialog
        open={confirmResend}
        busy={resending}
        title={`Resend the failed messages of job #${job.id}?`}
        confirmLabel="Resend"
        cancelLabel="Not now"
        onCancel={() => setConfirmResend(false)}
        onConfirm={async () => {
          if (!onResend) return;
          setResending(true);
          try {
            await onResend(job.id, alsoUnconfirmed);
          } catch (e) {
            toast.error(e instanceof Error ? e.message : "Could not resend");
          } finally {
            setResending(false);
            setConfirmResend(false);
          }
        }}
      >
        <p>
          {resendSummary(detail?.resendable?.failed ?? 0, detail?.resendable?.unconfirmed ?? 0, alsoUnconfirmed)}{" "}
          People who already got it, who opted out, or whose resend is already under way are left out.
        </p>
        {(detail?.resendable?.unconfirmed ?? 0) > 0 && (
          <label className="mt-3 flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              checked={alsoUnconfirmed}
              onChange={(e) => setAlsoUnconfirmed(e.target.checked)}
              className="mt-0.5"
            />
            <span>
              Also resend to the {detail?.resendable?.unconfirmed} whose send got no answer. They may
              already have received it and could get it twice.
            </span>
          </label>
        )}
      </ConfirmDialog>
      <ConfirmDialog
        open={confirmCancel}
        danger
        busy={cancelling}
        title={`Cancel job #${job.id}?`}
        confirmLabel="Cancel job"
        cancelLabel="Keep it"
        onCancel={() => setConfirmCancel(false)}
        onConfirm={async () => {
          setCancelling(true);
          try {
            await onCancel(job.id);
          } finally {
            setCancelling(false);
            setConfirmCancel(false);
          }
        }}
      >
        <p>
          {job.status === "running"
            ? "Messages already sent stay sent. The rest will not be sent."
            : "It will not be sent."}
        </p>
      </ConfirmDialog>
    </>
  );
}
