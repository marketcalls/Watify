"use client";

import Link from "next/link";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import ConfirmDialog from "@/components/ConfirmDialog";
import EmptyState from "@/components/EmptyState";
import RequireAuth from "@/components/RequireAuth";
import { useGroups } from "@/hooks/useGroups";
import { useJobActions } from "@/hooks/useJobs";
import { useWaState } from "@/hooks/useWaState";
import {
  ApiError,
  DEFAULT_MAX_DELAY_S,
  DEFAULT_MIN_DELAY_S,
  MAX_DELAY_S,
  type SendJobRead,
} from "@/lib/api";
import { formatWithZone, zoneLabel } from "@/lib/timeZone";

type Mode = "now" | "schedule";

function nowLocalIsoForInput(): string {
  // Returns "YYYY-MM-DDTHH:MM" suitable for <input type="datetime-local">,
  // in the user's local timezone, rounded up to the next minute.
  const d = new Date(Date.now() + 60_000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

export default function SendPage() {
  return (
    <RequireAuth>
      <SendInner />
    </RequireAuth>
  );
}

function SendInner() {
  const { list: groups, isLoading: groupsLoading } = useGroups();
  const { createSend } = useJobActions();
  const { waState } = useWaState();
  const ids = { group: useId(), message: useId(), when: useId() };
  // Set synchronously so two submits in the same instant cannot both pass.
  const inFlight = useRef(false);
  const [confirming, setConfirming] = useState(false);

  const [groupId, setGroupId] = useState<number | "">("");
  const [message, setMessage] = useState("");
  const [mode, setMode] = useState<Mode>("now");
  const [scheduleAt, setScheduleAt] = useState(nowLocalIsoForInput);
  const [minDelay, setMinDelay] = useState(DEFAULT_MIN_DELAY_S);
  const [maxDelay, setMaxDelay] = useState(DEFAULT_MAX_DELAY_S);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<SendJobRead | null>(null);

  useEffect(() => {
    if (groupId === "" && groups.length > 0) {
      setGroupId(groups[0].id);
    }
  }, [groups, groupId]);

  const selectedGroup = useMemo(
    () => groups.find((g) => g.id === groupId) ?? null,
    [groups, groupId]
  );

  const rangeError = minDelay > maxDelay ? "Min delay must be <= max delay." : null;
  const scheduledDate = mode === "schedule" ? new Date(scheduleAt) : null;
  const scheduleError =
    scheduledDate && (Number.isNaN(scheduledDate.getTime()) || scheduledDate.getTime() <= Date.now())
      ? "Pick a time in the future."
      : null;
  const waNotReady = waState != null && waState.state !== "ready";
  const canSubmit =
    !submitting &&
    selectedGroup != null &&
    selectedGroup.contact_count > 0 &&
    message.trim().length > 0 &&
    rangeError == null &&
    scheduleError == null &&
    minDelay >= 1 &&
    maxDelay <= MAX_DELAY_S;

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit || selectedGroup == null) return;
    setConfirming(true); // nothing is sent until the person confirms
  }

  async function doSend() {
    if (inFlight.current || selectedGroup == null) return;
    inFlight.current = true;
    setError(null);
    setCreated(null);
    setSubmitting(true);
    try {
      const schedule =
        mode === "now"
          ? "now"
          : // Convert local datetime input into a tz-aware ISO string.
            new Date(scheduleAt).toISOString();
      const job = await createSend({
        group_id: selectedGroup.id,
        message: message.trim(),
        schedule,
        min_delay_s: minDelay,
        max_delay_s: maxDelay,
      });
      setCreated(job);
      setMessage("");
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.status === 409) setError("Backend not ready or job already terminal.");
        else if (e.status === 422)
          // ApiError.message already pulls body.error (flat envelope from
          // backend HTTPException handler) or falls back to "HTTP 422".
          setError(e.message || "Invalid input. Check delay range and schedule.");
        else setError(e.message);
      } else {
        setError("Could not create the send job.");
      }
    } finally {
      inFlight.current = false;
      setSubmitting(false);
      setConfirming(false);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Send Message</h1>
        <p className="text-sm text-zinc-600 dark:text-zinc-400 mt-1">
          Compose a message and dispatch immediately or schedule for later.
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start">
      <form
        onSubmit={onSubmit}
        className="space-y-5 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 shadow-sm"
      >
        <div className="space-y-1">
          <label htmlFor={ids.group} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            Group
          </label>
          {groupsLoading && groups.length === 0 ? (
            <p className="text-sm text-zinc-600 dark:text-zinc-400">Loading groups...</p>
          ) : groups.length === 0 ? (
            <EmptyState
              title="No groups yet"
              body="Create a contact group before composing a message."
              cta={
                <Link
                  href="/groups"
                  className="inline-flex rounded-md bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800"
                >
                  Go to Groups
                </Link>
              }
            />
          ) : (
            <select
              id={ids.group}
              value={groupId === "" ? "" : String(groupId)}
              onChange={(e) => setGroupId(e.target.value === "" ? "" : Number(e.target.value))}
              className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 text-sm"
            >
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name} ({g.contact_count} contact
                  {g.contact_count === 1 ? "" : "s"})
                </option>
              ))}
            </select>
          )}
          {selectedGroup != null && selectedGroup.contact_count === 0 && (
            <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">
              This group has no contacts yet. Add at least one in{" "}
              <Link href="/groups" className="underline">
                Groups
              </Link>
              .
            </p>
          )}
        </div>

        <div className="space-y-1">
          <label htmlFor={ids.message} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            Message
          </label>
          <textarea
            id={ids.message}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            rows={5}
            maxLength={4096}
            placeholder="Type the message you want to broadcast..."
            className="w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-2 text-sm font-mono"
          />
          <div className="text-xs text-zinc-600 dark:text-zinc-400 text-right">{message.length} / 4096</div>
        </div>

        <div className="space-y-2">
          <span id={`${ids.when}-h`} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            When
          </span>
          {/* biome-ignore lint/a11y/useSemanticElements: a segmented control; a fieldset would add a border and padding */}
          <div className="inline-flex rounded-lg border border-zinc-300 dark:border-zinc-700 p-0.5" role="group" aria-labelledby={`${ids.when}-h`}>
            <ModeButton active={mode === "now"} onClick={() => setMode("now")} label="Send Now" />
            <ModeButton
              active={mode === "schedule"}
              onClick={() => setMode("schedule")}
              label="Schedule"
            />
          </div>
          {mode === "schedule" && (
            <div className="space-y-1">
              <input
                id={ids.when}
                aria-label="Date and time to send"
                aria-describedby={`${ids.when}-zone`}
                type="datetime-local"
                value={scheduleAt}
                onChange={(e) => setScheduleAt(e.target.value)}
                className="rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 text-sm"
              />
              <p id={`${ids.when}-zone`} className="text-xs text-zinc-600 dark:text-zinc-400">
                Time zone: <span className="font-medium">{zoneLabel(scheduledDate ?? new Date())}</span>{" "}
                (this computer&apos;s zone)
                {scheduledDate && !Number.isNaN(scheduledDate.getTime())
                  ? ` — sends ${formatWithZone(scheduledDate)}`
                  : ""}
              </p>
              {scheduleError && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{scheduleError}</p>}
            </div>
          )}
        </div>

        <details className="group rounded-lg border border-zinc-200 dark:border-zinc-800 px-3 py-2">
          <summary className="cursor-pointer text-sm font-medium text-zinc-700 dark:text-zinc-300">
            Pacing: {minDelay} to {maxDelay} seconds between people
          </summary>
          <div className="mt-3 space-y-1">
          <span className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            Per-recipient delay (seconds)
          </span>
          <div className="flex items-center gap-2">
            <NumberField
              label="Min"
              value={minDelay}
              onChange={setMinDelay}
              min={1}
              max={MAX_DELAY_S}
            />
            <span className="text-zinc-600 dark:text-zinc-400">to</span>
            <NumberField
              label="Max"
              value={maxDelay}
              onChange={setMaxDelay}
              min={1}
              max={MAX_DELAY_S}
            />
          </div>
          <p className="text-xs text-zinc-600 dark:text-zinc-400">
            Each recipient gets a random delay between {minDelay} and {maxDelay} seconds before its
            send. One message at a time.
          </p>
          {rangeError && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{rangeError}</p>}
          </div>
        </details>

        {waNotReady && (
          <div
            role="status"
            className="rounded-md border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950 p-3 text-xs text-amber-800 dark:text-amber-200"
          >
            WhatsApp is not connected right now ({waState?.state}). Messages will fail unless it
            reconnects within about 30 seconds.{" "}
            <Link href="/connect" className="underline font-medium">
              Open Connect
            </Link>
            .
          </div>
        )}

        {error && (
          <div className="rounded-md border border-rose-200 dark:border-rose-900 bg-rose-50 dark:bg-rose-950 p-3 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </div>
        )}

        <div className="flex items-center justify-between gap-3">
          <p className="text-xs text-zinc-600 dark:text-zinc-400">
            {selectedGroup
              ? `Will dispatch to ${selectedGroup.contact_count} contact${
                  selectedGroup.contact_count === 1 ? "" : "s"
                } in "${selectedGroup.name}".`
              : "Pick a group above."}
          </p>
          <button
            type="submit"
            disabled={!canSubmit}
            className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:bg-zinc-300 dark:disabled:bg-zinc-700 disabled:cursor-not-allowed"
          >
            {submitting ? "Submitting..." : mode === "now" ? "Send Now" : "Schedule send"}
          </button>
        </div>
      </form>

      <aside aria-label="Message preview" className="space-y-3 lg:sticky lg:top-20">
        <h2 className="text-sm font-semibold text-zinc-700 dark:text-zinc-300">Preview</h2>
        <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-100 dark:bg-zinc-900 p-4">
          <div className="ml-auto w-fit max-w-[92%] rounded-2xl rounded-tr-sm bg-emerald-100 dark:bg-emerald-900 px-3 py-2 text-sm text-zinc-900 dark:text-emerald-50 shadow-sm">
            {message.trim() ? (
              <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{message}</p>
            ) : (
              <p className="text-zinc-600 dark:text-emerald-200/80">Your message will look like this.</p>
            )}
            <div className="mt-1 text-right text-[11px] text-zinc-600 dark:text-emerald-200/80">
              {mode === "now" ? "now" : scheduledDate && !Number.isNaN(scheduledDate.getTime()) ? formatWithZone(scheduledDate) : "scheduled"}
            </div>
          </div>
        </div>
        <ul className="space-y-1 text-xs text-zinc-600 dark:text-zinc-400">
          <li>
            Goes to{" "}
            <span className="font-medium text-zinc-800 dark:text-zinc-200">
              {selectedGroup ? `${selectedGroup.contact_count} ${selectedGroup.contact_count === 1 ? "person" : "people"} in ${selectedGroup.name}` : "no group yet"}
            </span>
          </li>
          <li>One at a time, {minDelay} to {maxDelay} seconds apart.</li>
          <li>People on your do-not-message list are skipped.</li>
        </ul>
      </aside>
      </div>

      <ConfirmDialog
        open={confirming}
        title={mode === "now" ? "Send this message now?" : "Schedule this message?"}
        confirmLabel={mode === "now" ? "Send now" : "Schedule it"}
        busy={submitting}
        onConfirm={doSend}
        onCancel={() => setConfirming(false)}
      >
        <p>
          <span className="font-medium text-zinc-900 dark:text-zinc-100">
            {selectedGroup?.contact_count} {selectedGroup?.contact_count === 1 ? "person" : "people"}
          </span>{" "}
          in &ldquo;{selectedGroup?.name}&rdquo;
        </p>
        <p>
          {mode === "now"
            ? "Right away."
            : scheduledDate
              ? `${formatWithZone(scheduledDate)} (${zoneLabel(scheduledDate)}).`
              : ""}
        </p>
        <p className="rounded-md bg-zinc-100 dark:bg-zinc-950 p-2 font-mono text-xs whitespace-pre-wrap break-words">
          {message.trim().length > 200 ? `${message.trim().slice(0, 200)}...` : message.trim()}
        </p>
        <p className="text-xs">WhatsApp messages cannot be recalled once sent.</p>
      </ConfirmDialog>

      {created && (
        <div className="rounded-lg border border-emerald-200 dark:border-emerald-900 bg-emerald-50 dark:bg-emerald-950 p-5 text-sm text-emerald-800 dark:text-emerald-300">
          <p>
            Job <span className="font-mono">#{created.id}</span> queued (status:{" "}
            <span className="font-medium">{created.status}</span>).
          </p>
          <p className="mt-1">
            <Link href="/history" className="underline text-emerald-700 dark:text-emerald-300">
              View in History
            </Link>
          </p>
        </div>
      )}
    </div>
  );
}

function ModeButton({
  active,
  onClick,
  label,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-md px-4 py-1.5 text-sm font-medium transition ${
        active
          ? "bg-emerald-700 text-white shadow-sm"
          : "text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
      }`}
    >
      {label}
    </button>
  );
}

function NumberField({
  label,
  value,
  onChange,
  min,
  max,
}: {
  label: string;
  value: number;
  onChange: (n: number) => void;
  min: number;
  max: number;
}) {
  return (
    <label className="flex items-center gap-1">
      <span className="text-xs text-zinc-600 dark:text-zinc-400">{label}</span>
      <input
        type="number"
        value={value}
        min={min}
        max={max}
        onChange={(e) => {
          const n = Number(e.target.value);
          if (Number.isFinite(n)) onChange(Math.min(max, Math.max(min, n)));
        }}
        className="w-20 rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 text-sm"
      />
    </label>
  );
}
