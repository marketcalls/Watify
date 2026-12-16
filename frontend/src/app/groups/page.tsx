"use client";

import { useEffect, useId, useState } from "react";
import ConfirmDialog from "@/components/ConfirmDialog";
import EmptyState from "@/components/EmptyState";
import BulkAddModal from "@/components/groups/BulkAddModal";
import FindPerson from "@/components/groups/FindPerson";
import { toast } from "@/components/Toaster";
import { formatPhone, initials } from "@/lib/format";
import RequireAuth from "@/components/RequireAuth";
import { useGroupDetail } from "@/hooks/useGroupDetail";
import { useGroups } from "@/hooks/useGroups";
import { ApiError, CONSENT_LABELS, GROUP_MAX } from "@/lib/api";

function isSchemaRefusal(body: unknown): boolean {
  const fields = typeof body === "object" && body ? (body as { fields?: unknown }).fields : null;
  return Array.isArray(fields) && fields.some((f) => f && typeof f === "object" && (f as { field?: string }).field !== "request");
}

export default function GroupsPage() {
  return (
    <RequireAuth>
      <GroupsInner />
    </RequireAuth>
  );
}

function GroupsInner() {
  const { list, isLoading, createGroup, deleteGroup } = useGroups();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [newName, setNewName] = useState("");
  const [createError, setCreateError] = useState<string | null>(null);

  useEffect(() => {
    if (selectedId == null && list.length > 0) {
      setSelectedId(list[0].id);
    }
  }, [list, selectedId]);

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setCreateError(null);
    const name = newName.trim();
    if (!name) return;
    try {
      const g = await createGroup(name);
      setNewName("");
      setSelectedId(g.id);
    } catch (e) {
      if (e instanceof ApiError) {
        setCreateError(e.status === 409 ? "A group with that name already exists." : e.message);
      } else {
        setCreateError("Could not create the group.");
      }
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Contact Groups</h1>
        <p className="text-sm text-zinc-600 dark:text-zinc-400 mt-1">
          Create contact groups of up to {GROUP_MAX} people each, such as a bootcamp batch or a webinar list.
        </p>
      </header>

      <FindPerson onOpenGroup={setSelectedId} />

      <div className="grid grid-cols-1 lg:grid-cols-[280px_1fr] gap-4">
        <aside className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3">
          <h2 className="text-sm font-semibold">Groups</h2>

          {isLoading && list.length === 0 ? (
            <p className="text-sm text-zinc-600 dark:text-zinc-400">Loading...</p>
          ) : null}

          {list.length === 0 && !isLoading ? (
            <p className="text-sm text-zinc-600 dark:text-zinc-400">No groups yet.</p>
          ) : (
            <ul className="space-y-1">
              {list.map((g) => {
                const active = g.id === selectedId;
                return (
                  <li key={g.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(g.id)}
                      className={`w-full text-left rounded-md px-2 py-1.5 text-sm flex items-center justify-between gap-2 transition ${
                        active
                          ? "bg-emerald-100 dark:bg-emerald-950 text-emerald-900 dark:text-emerald-200"
                          : "hover:bg-zinc-100 dark:hover:bg-zinc-800"
                      }`}
                    >
                      <span className="truncate">{g.name}</span>
                      <span className="text-xs text-zinc-600 dark:text-zinc-400 shrink-0">
                        {g.contact_count}/{GROUP_MAX}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}

          <form
            onSubmit={onCreate}
            className="pt-3 border-t border-zinc-200 dark:border-zinc-800 space-y-2"
          >
            <label
              htmlFor="new-group"
              className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400"
            >
              New group
            </label>
            <div className="flex gap-2">
              <input
                id="new-group"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="e.g. crew"
                maxLength={80}
                className="min-w-0 flex-1 rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1.5 text-sm"
              />
              <button
                type="submit"
                className="shrink-0 rounded-md bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800"
              >
                Create
              </button>
            </div>
            {createError && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{createError}</p>}
          </form>
        </aside>

        <section className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5">
          {selectedId == null ? (
            <EmptyState
              title="No group selected"
              body="Pick a group on the left, or create one to start adding contacts."
            />
          ) : (
            <GroupDetailPanel
              groupId={selectedId}
              onDelete={async () => {
                try {
                  await deleteGroup(selectedId);
                  setSelectedId(null);
                } catch (e) {
                  const body = (e as { body?: { error?: string; detail?: string } }).body;
                  toast.error(
                    body?.error === "group_has_active_jobs"
                      ? "This group still has messages waiting or being sent. Cancel them on the History page first."
                      : "Could not delete the group."
                  );
                }
              }}
            />
          )}
        </section>
      </div>
    </div>
  );
}

function GroupDetailPanel({
  groupId,
  onDelete,
}: {
  groupId: number;
  onDelete: () => Promise<void>;
}) {
  const { detail, isLoading, addContact, removeContact, bulkAddContacts } = useGroupDetail(groupId);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [consent, setConsent] = useState("");
  const [rowErr, setRowErr] = useState<string | null>(null);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [removeTarget, setRemoveTarget] = useState<{ id: number; name: string } | null>(null);
  const nameId = useId();
  const phoneId = useId();
  const consentId = useId();

  if (isLoading || !detail) {
    return <p className="text-sm text-zinc-600 dark:text-zinc-400">Loading group...</p>;
  }

  const remaining = GROUP_MAX - detail.contacts.length;
  const full = remaining <= 0;

  async function onAdd(e: React.FormEvent) {
    e.preventDefault();
    setRowErr(null);
    if (!name.trim() || !phone.trim()) return;
    try {
      await addContact(name.trim(), phone.trim(), consent || undefined);
      setName("");
      setPhone("");
      setConsent("");
    } catch (e) {
      if (e instanceof ApiError) {
        if (e.status === 409 && e.message === "duplicate_contact")
          setRowErr("That number is already in this group.");
        else if (e.status === 409) setRowErr(`This group is full (${GROUP_MAX}).`);
        else if (e.status === 422)
          // A route that refuses the number explains why (for example, it needs a
          // country code): show that. A schema refusal lists fields with technical
          // messages, so say it in plain words.
          setRowErr(
            isSchemaRefusal(e.body)
              ? "Name or phone is not valid. Include the country code, e.g. +91 98765 43210."
              : e.message,
          );
        else setRowErr(e.message);
      } else {
        setRowErr("Could not add contact.");
      }
    }
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{detail.name}</h2>
          <p className="text-xs text-zinc-600 dark:text-zinc-400">
            {detail.contacts.length}/{GROUP_MAX} contacts
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setBulkOpen(true)}
            disabled={full}
            className="rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-3 py-1.5 text-sm hover:bg-zinc-50 dark:hover:bg-zinc-800 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            Bulk add
          </button>
          <button
            type="button"
            onClick={() => setConfirmDelete(true)}
            className="rounded-md border border-rose-300 dark:border-rose-900 bg-white dark:bg-zinc-950 px-3 py-1.5 text-sm text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-950"
          >
            Delete group
          </button>
        </div>
      </header>

      <form
        onSubmit={onAdd}
        className="flex flex-wrap items-end gap-2 rounded-md border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3"
      >
        <div className="flex-1 min-w-[140px]">
          <label htmlFor={nameId} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            Name
          </label>
          <input
            id={nameId}
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={full}
            maxLength={80}
            className="mt-1 w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-1.5 text-sm disabled:opacity-50"
            placeholder="Priya"
          />
        </div>
        <div className="flex-1 min-w-[180px]">
          <label htmlFor={phoneId} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            Phone
          </label>
          <input
            id={phoneId}
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            disabled={full}
            maxLength={40}
            className="mt-1 w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-1.5 text-sm disabled:opacity-50"
            placeholder="+91 9876543210"
          />
        </div>
        <div className="min-w-[160px]">
          <label htmlFor={consentId} className="block text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            Agreed to messages
          </label>
          <select
            id={consentId}
            value={consent}
            onChange={(e) => setConsent(e.target.value)}
            disabled={full}
            className="mt-1 w-full rounded-md border border-zinc-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-1.5 text-sm disabled:opacity-50"
          >
            <option value="">Not recorded</option>
            {Object.entries(CONSENT_LABELS).map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={full}
          className="rounded-md bg-emerald-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:bg-zinc-300 dark:disabled:bg-zinc-700 disabled:cursor-not-allowed"
        >
          {full ? "Group full" : "Add contact"}
        </button>
      </form>

      {detail.contacts.some((c) => !c.consent_source) && (
        <p className="text-xs text-zinc-600 dark:text-zinc-400">
          {detail.contacts.filter((c) => !c.consent_source).length} of {detail.contacts.length} contacts have no record
          of agreeing to be messaged. Only message people who asked to hear from you.
        </p>
      )}

      {rowErr && <p role="alert" className="text-xs text-rose-600 dark:text-rose-400">{rowErr}</p>}

      <div className="overflow-x-auto rounded-md border border-zinc-200 dark:border-zinc-800">
        <table className="w-full text-sm">
          <thead className="bg-zinc-50 dark:bg-zinc-950 text-left text-xs uppercase tracking-wide text-zinc-600 dark:text-zinc-400">
            <tr>
              <th className="px-3 py-2">Name</th>
              <th className="px-3 py-2">Phone</th>
              <th className="hidden sm:table-cell px-3 py-2">Agreed</th>
              <th className="px-3 py-2 w-20">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
            {detail.contacts.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-3 py-4">
                  <EmptyState
                    title="No contacts yet"
                    body={`Add one above or paste up to ${GROUP_MAX} rows with the Bulk add button.`}
                  />
                </td>
              </tr>
            ) : (
              detail.contacts.map((c) => (
                <tr key={c.id} className="hover:bg-zinc-50 dark:hover:bg-zinc-950">
                  <td className="px-3 py-2 [overflow-wrap:anywhere]">
                    <span className="flex items-center gap-3">
                      <span
                        aria-hidden
                        className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-emerald-100 dark:bg-emerald-950 text-xs font-semibold text-emerald-800 dark:text-emerald-300"
                      >
                        {initials(c.name)}
                      </span>
                      <span>{c.name}</span>
                    </span>
                  </td>
                  <td className="px-3 py-2 font-mono text-xs whitespace-nowrap">
                    {formatPhone(c.phone_e164)}
                    <span className="mt-0.5 block font-sans text-zinc-600 dark:text-zinc-400 sm:hidden">
                      {c.consent_source ? `Agreed: ${CONSENT_LABELS[c.consent_source] ?? c.consent_source}` : "Agreement not recorded"}
                    </span>
                  </td>
                  <td className="hidden sm:table-cell px-3 py-2 text-xs whitespace-nowrap">
                    {c.consent_source ? (
                      <span title={c.consent_note || undefined}>{CONSENT_LABELS[c.consent_source] ?? c.consent_source}</span>
                    ) : (
                      <span className="text-zinc-600 dark:text-zinc-400">Not recorded</span>
                    )}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <button
                      type="button"
                      onClick={() => setRemoveTarget({ id: c.id, name: c.name })}
                      aria-label={`Remove ${c.name}`}
                      className="text-xs text-rose-600 dark:text-rose-400 hover:underline"
                    >
                      remove
                    </button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <ConfirmDialog
        open={confirmDelete}
        danger
        busy={deleting}
        title={`Delete the group "${detail.name}"?`}
        confirmLabel="Delete group"
        cancelLabel="Keep it"
        onCancel={() => setConfirmDelete(false)}
        onConfirm={async () => {
          setDeleting(true);
          try {
            await onDelete();
          } finally {
            setDeleting(false);
            setConfirmDelete(false);
          }
        }}
      >
        <p>
          This removes the group and its {detail.contacts.length}{" "}
          {detail.contacts.length === 1 ? "contact" : "contacts"}. It cannot be undone. Messages
          already sent stay in the History page.
        </p>
      </ConfirmDialog>

      <ConfirmDialog
        open={removeTarget != null}
        danger
        title={`Remove ${removeTarget?.name ?? "this contact"}?`}
        confirmLabel="Remove"
        cancelLabel="Keep"
        onCancel={() => setRemoveTarget(null)}
        onConfirm={async () => {
          if (removeTarget) await removeContact(removeTarget.id);
          setRemoveTarget(null);
        }}
      >
        <p>They will no longer receive messages sent to this group.</p>
      </ConfirmDialog>

      <BulkAddModal
        open={bulkOpen}
        onClose={() => setBulkOpen(false)}
        remaining={remaining}
        onSubmit={async (rows) => {
          const res = await bulkAddContacts(rows);
          return { inserted: res.inserted.length, skipped: res.skipped.length };
        }}
      />
    </div>
  );
}
