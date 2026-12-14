"use client";

import { useId, useState } from "react";
import useSWR from "swr";
import ConfirmDialog from "@/components/ConfirmDialog";
import { toast } from "@/components/Toaster";
import { ApiError, api } from "@/lib/api";

type PrivacyInfo = { retention_days: number; session_encrypted: boolean };
type EraseResult = { contacts_deleted: number; recipient_rows_erased: number; audit_rows_cleaned: number };

/** Privacy tools on the Profile page: export everything, erase one person, and what is kept and for how long. */
export default function PrivacyCard() {
  const phoneId = useId();
  const { data: info } = useSWR<PrivacyInfo>("/api/privacy/info", () => api.get<PrivacyInfo>("/api/privacy/info"), {
    revalidateOnFocus: false,
  });
  const [phone, setPhone] = useState("");
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onExport() {
    setExporting(true);
    try {
      const data = await api.get<unknown>("/api/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "watify-export.json";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success("Your data was exported to watify-export.json");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not export your data");
    } finally {
      setExporting(false);
    }
  }

  async function onErase() {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<EraseResult>("/api/privacy/erase", { phone: phone.trim(), confirm: true });
      toast.success(
        `Erased ${phone.trim()}: ${r.contacts_deleted} contact${r.contacts_deleted === 1 ? "" : "s"} removed, ` +
          `${r.recipient_rows_erased} history row${r.recipient_rows_erased === 1 ? "" : "s"} cleaned.`,
      );
      setPhone("");
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 422 && !/try again/i.test(e.message)
          ? "That does not look like a phone number. Use the international form, for example +91 9876543210."
          : e instanceof Error
            ? e.message
            : "Could not erase.",
      );
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  const days = info?.retention_days ?? 0;
  return (
    <section className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-6 space-y-5">
      <div>
        <h2 className="text-base font-semibold">Privacy and your data</h2>
        <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
          {info == null
            ? "Loading how long your history is kept..."
            : days > 0
              ? `Finished jobs, their recipients and old activity records are deleted automatically after ${days} days. Groups, contacts and the do-not-message list are never deleted automatically.`
              : "Your send history is kept until you delete it. Nothing is deleted automatically."}
        </p>
        {info && !info.session_encrypted && (
          <p className="mt-2 text-sm text-amber-800 dark:text-amber-300">
            The linked WhatsApp session is stored as a plain file on the server. Ask whoever runs the server to set
            WATIFY_SESSION_ENCRYPTION_KEY so it is stored encrypted.
          </p>
        )}
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-medium">Export my data</h3>
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          Download everything Watify stores (groups, contacts, every job with its recipients, the do-not-message list and
          your keys without their secrets) as one file.
        </p>
        <button
          type="button"
          onClick={onExport}
          disabled={exporting}
          className="rounded-md border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-sm font-medium hover:bg-zinc-50 dark:hover:bg-zinc-800 disabled:opacity-50"
        >
          {exporting ? "Exporting..." : "Export my data"}
        </button>
      </div>

      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (phone.trim()) setAsking(true);
        }}
      >
        <h3 className="text-sm font-medium">Erase a person</h3>
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          Removes one person&apos;s number and name from your contacts, from every job&apos;s history and from the activity
          records. The counts in History stay correct. If they are on the do-not-message list they stay on it, so they
          are still never messaged.
        </p>
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex-1 min-w-[200px]">
            <label htmlFor={phoneId} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
              Phone number to erase
            </label>
            <input
              id={phoneId}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              maxLength={40}
              inputMode="tel"
              autoComplete="off"
              placeholder="+91 9876543210"
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${phoneId}-err` : undefined}
              className="mt-1 w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-1.5 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={!phone.trim() || busy}
            className="rounded-md border border-rose-300 dark:border-rose-800 px-3 py-1.5 text-sm font-medium text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-950 disabled:opacity-50"
          >
            Erase this person
          </button>
        </div>
        {error && (
          <p id={`${phoneId}-err`} role="alert" className="text-xs text-rose-600 dark:text-rose-400">
            {error}
          </p>
        )}
      </form>

      <ConfirmDialog
        open={asking}
        danger
        busy={busy}
        title={`Erase ${phone.trim()}?`}
        confirmLabel="Erase"
        cancelLabel="Keep"
        onCancel={() => setAsking(false)}
        onConfirm={onErase}
      >
        <p>
          Their name and number are removed from contacts and from every job&apos;s history. This cannot be undone. Old
          backups are not changed.
        </p>
      </ConfirmDialog>
    </section>
  );
}
