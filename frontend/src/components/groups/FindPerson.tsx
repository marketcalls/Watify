"use client";

import { useEffect, useId, useState } from "react";
import useSWR, { mutate } from "swr";
import ConfirmDialog from "@/components/ConfirmDialog";
import { toast } from "@/components/Toaster";
import { formatPhone } from "@/lib/format";
import { type ContactSearchHit, contacts, groups } from "@/lib/api";

const MIN_CHARS = 2;

/** Find a person across every group (by part of a name, or digits of a number) and remove them from a group. */
export default function FindPerson({ onOpenGroup }: { onOpenGroup: (groupId: number) => void }) {
  const inputId = useId();
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [target, setTarget] = useState<ContactSearchHit | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);

  const active = q.length >= MIN_CHARS;
  const key = active ? `/api/contacts?q=${q}` : null;
  const { data, error, isLoading } = useSWR<ContactSearchHit[]>(key, () => contacts.search(q), {
    revalidateOnFocus: false,
  });

  async function doRemove() {
    if (!target) return;
    setBusy(true);
    try {
      await groups.removeContact(target.group_id, target.id);
      await Promise.all([mutate(key), mutate("/api/groups"), mutate(`/api/groups/${target.group_id}`)]);
      toast.success(`Removed ${target.name} from ${target.group_name}`);
      setTarget(null);
    } catch {
      toast.error("Could not remove the contact.");
    } finally {
      setBusy(false);
    }
  }

  let status = "";
  if (active && !isLoading && !error && data) {
    status = data.length === 0 ? "Nobody matches." : `${data.length} match${data.length === 1 ? "" : "es"}`;
  }

  return (
    <section
      aria-labelledby={`${inputId}-h`}
      className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3"
    >
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <h2 id={`${inputId}-h`} className="text-sm font-semibold">
            Find a person
          </h2>
          <label htmlFor={inputId} className="sr-only">
            Find a person in any group
          </label>
          <input
            id={inputId}
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Name, or at least 3 digits of the number"
            maxLength={80}
            autoComplete="off"
            className="mt-2 w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm"
          />
        </div>
        <p role="status" aria-live="polite" className="text-xs text-zinc-600 dark:text-zinc-400 pb-2">
          {status}
        </p>
      </div>

      {error ? (
        <p role="alert" className="text-sm text-rose-600 dark:text-rose-400">
          Could not search. Try again.
        </p>
      ) : null}

      {active && data && data.length > 0 ? (
        <ul className="divide-y divide-zinc-200 dark:divide-zinc-800 rounded-md border border-zinc-200 dark:border-zinc-800">
          {data.map((h) => (
            <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <div className="min-w-0">
                <p className="font-medium break-words">{h.name}</p>
                <p className="font-mono text-xs text-zinc-600 dark:text-zinc-400">{formatPhone(h.phone_e164)}</p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => onOpenGroup(h.group_id)}
                  className="min-h-11 rounded-md border border-zinc-300 dark:border-zinc-700 px-3 text-xs sm:min-h-0 sm:py-1.5"
                  aria-label={`Open group ${h.group_name}`}
                >
                  In {h.group_name}
                </button>
                <button
                  type="button"
                  onClick={() => setTarget(h)}
                  className="min-h-11 rounded-md px-3 text-xs text-rose-600 dark:text-rose-400 hover:underline sm:min-h-0 sm:py-1.5"
                  aria-label={`Remove ${h.name} from ${h.group_name}`}
                >
                  Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}

      <ConfirmDialog
        open={target != null}
        danger
        busy={busy}
        title={target ? `Remove ${target.name} from ${target.group_name}?` : "Remove this contact?"}
        confirmLabel="Remove"
        cancelLabel="Keep"
        onCancel={() => setTarget(null)}
        onConfirm={doRemove}
      >
        <p>
          They stay in any other group they are in, and the send history keeps their name. A message that is already
          waiting to be sent may still go to them: cancel it on the History page first.
        </p>
      </ConfirmDialog>
    </section>
  );
}
