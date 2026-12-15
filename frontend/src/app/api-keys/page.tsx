"use client";

import { useState } from "react";
import useSWR from "swr";
import ConfirmDialog from "@/components/ConfirmDialog";
import RequireAuth from "@/components/RequireAuth";
import { toast } from "@/components/Toaster";
import { ApiError, type ApiKeyCreated, type ApiKeyRead, apiKeys } from "@/lib/api";

export default function ApiKeysPage() {
  return (
    <RequireAuth>
      <Inner />
    </RequireAuth>
  );
}

function when(iso: string | null, empty = "never"): string {
  return iso ? new Date(iso).toLocaleString() : empty;
}

function problem(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    if (e.status === 401) return "That password is not right.";
    if (e.status === 409) return "Too many active keys. Revoke one you no longer use.";
    if (e.status === 429) return "Too many tries. Wait a minute.";
  }
  return fallback;
}

const EXPIRY: { label: string; days: number | null }[] = [
  { label: "90 days", days: 90 },
  { label: "30 days", days: 30 },
  { label: "1 year", days: 365 },
  { label: "Never", days: null },
];

function Inner() {
  const { data: keys, mutate } = useSWR("api-keys", () => apiKeys.list());
  const { data: scopes } = useSWR("api-scopes", () => apiKeys.scopes());
  const { data: audit, mutate: mutateAudit } = useSWR("api-audit", () => apiKeys.audit());
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const [expiry, setExpiry] = useState(0);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [revoking, setRevoking] = useState<ApiKeyRead | null>(null);
  const [rotating, setRotating] = useState<ApiKeyRead | null>(null);
  const [rotatePw, setRotatePw] = useState("");

  const chosen = picked ?? new Set((scopes ?? []).filter((s) => s.default).map((s) => s.name));

  function toggle(n: string) {
    const next = new Set(chosen);
    if (next.has(n)) next.delete(n);
    else next.add(n);
    setPicked(next);
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (busy || !name.trim() || chosen.size === 0 || !password) return;
    setBusy(true);
    try {
      setCreated(
        await apiKeys.create({
          name: name.trim(),
          scopes: [...chosen],
          expires_in_days: EXPIRY[expiry].days,
          password,
        }),
      );
      setName("");
      setPassword("");
      await mutate();
    } catch (err) {
      toast.error(problem(err, "Could not create the key."));
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Copied");
    } catch {
      toast.error("Could not copy. Select the key and copy it by hand.");
    }
  }

  async function doRevoke() {
    if (!revoking) return;
    setBusy(true);
    try {
      await apiKeys.revoke(revoking.id);
      await mutate();
      toast.success(`Revoked “${revoking.name}”`);
    } catch {
      toast.error("Could not revoke the key.");
    } finally {
      setBusy(false);
      setRevoking(null);
    }
  }

  async function doRotate() {
    if (!rotating || !rotatePw) return;
    setBusy(true);
    try {
      setCreated(await apiKeys.rotate(rotating.id, rotatePw));
      await mutate();
      setRotating(null);
      setRotatePw("");
    } catch (err) {
      toast.error(problem(err, "Could not replace the key."));
    } finally {
      setBusy(false);
    }
  }

  const active = (keys ?? []).filter((k) => !k.revoked_at);
  const revoked = (keys ?? []).filter((k) => k.revoked_at);
  const field =
    "min-w-0 rounded-md border border-zinc-300 dark:border-zinc-700 bg-transparent px-3 py-2 text-sm";

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">API access</h1>
        <p className="text-sm text-zinc-600 dark:text-zinc-400 mt-1">
          Let an agent or script manage your groups and contacts without this website. Make one key per agent and
          give it only what it needs, so you can switch one off without touching the others.
        </p>
      </header>

      <section className="rounded-lg border border-zinc-200 dark:border-zinc-800 p-4 space-y-3">
        <h2 className="font-medium">Create a key</h2>
        <form onSubmit={create} className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <label htmlFor="key-name" className="sr-only">
              Key name
            </label>
            <input
              id="key-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={80}
              placeholder="Name, for example Grok bot"
              className={`${field} flex-1 basis-56`}
            />
            <label htmlFor="key-expiry" className="sr-only">
              Expires after
            </label>
            <select
              id="key-expiry"
              value={expiry}
              onChange={(e) => setExpiry(Number(e.target.value))}
              className={field}
            >
              {EXPIRY.map((x, i) => (
                <option key={x.label} value={i}>
                  Expires: {x.label}
                </option>
              ))}
            </select>
          </div>

          <fieldset className="space-y-1.5">
            <legend className="text-sm font-medium">What this key may do</legend>
            {(scopes ?? []).map((s) => (
              <label key={s.name} className={`flex items-start gap-2 text-sm ${s.available ? "" : "opacity-50"}`}>
                <input
                  type="checkbox"
                  className="mt-1"
                  disabled={!s.available}
                  checked={s.available && chosen.has(s.name)}
                  onChange={() => toggle(s.name)}
                />
                <span>
                  <code className="text-xs">{s.name}</code> {s.description}
                </span>
              </label>
            ))}
          </fieldset>

          <div className="flex flex-wrap gap-2">
            <label htmlFor="key-password" className="sr-only">
              Your password
            </label>
            <input
              id="key-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Your password, to confirm"
              className={`${field} flex-1 basis-56`}
            />
            <button
              type="submit"
              disabled={busy || !name.trim() || chosen.size === 0 || !password}
              className="shrink-0 rounded-md bg-zinc-900 text-white dark:bg-white dark:text-zinc-900 px-4 py-2 text-sm disabled:opacity-50"
            >
              Create key
            </button>
          </div>
        </form>

        {created ? (
          <div role="status" className="rounded-md border border-amber-400 bg-amber-50 dark:bg-amber-950/30 p-3 space-y-2">
            <p className="text-sm font-medium">Copy this key now. It will not be shown again.</p>
            <code
              data-testid="new-key"
              className="block break-all rounded bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 px-2 py-1.5 text-xs"
            >
              {created.secret}
            </code>
            <div className="flex gap-2">
              <button type="button" onClick={() => copy(created.secret)} className="rounded-md border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-sm">
                Copy key
              </button>
              <button type="button" onClick={() => setCreated(null)} className="rounded-md border border-zinc-300 dark:border-zinc-700 px-3 py-1.5 text-sm">
                I have saved it
              </button>
            </div>
          </div>
        ) : null}
      </section>

      <section className="space-y-2">
        <h2 className="font-medium">Active keys</h2>
        {active.length === 0 ? (
          <p className="text-sm text-zinc-600 dark:text-zinc-400">No keys yet. Create one above.</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
            <table className="w-full text-sm">
              <thead className="text-left text-zinc-600 dark:text-zinc-400">
                <tr>
                  <th className="px-3 py-2 font-medium">Name</th>
                  <th className="px-3 py-2 font-medium">Starts with</th>
                  <th className="px-3 py-2 font-medium">Can do</th>
                  <th className="px-3 py-2 font-medium">Expires</th>
                  <th className="px-3 py-2 font-medium">Last used</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody>
                {active.map((k) => (
                  <tr key={k.id} className="border-t border-zinc-200 dark:border-zinc-800 align-top">
                    <td className="px-3 py-2">{k.name}</td>
                    <td className="px-3 py-2 font-mono text-xs">{k.prefix}…</td>
                    <td className="px-3 py-2 text-xs">{k.scopes.join(", ")}</td>
                    <td className="px-3 py-2">{when(k.expires_at)}</td>
                    <td className="px-3 py-2">{when(k.last_used_at)}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => setRotating(k)}
                        aria-label={`Replace ${k.name}`}
                        className="mr-2 rounded-md border border-zinc-300 dark:border-zinc-700 px-3 py-1 text-xs"
                      >
                        Replace
                      </button>
                      <button
                        type="button"
                        onClick={() => setRevoking(k)}
                        aria-label={`Revoke ${k.name}`}
                        className="rounded-md border border-red-300 text-red-700 dark:text-red-400 px-3 py-1 text-xs"
                      >
                        Revoke
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {revoked.length > 0 ? (
          <p className="text-xs text-zinc-600 dark:text-zinc-400">{revoked.length} revoked key(s) no longer work.</p>
        ) : null}
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="font-medium">Recent activity</h2>
          <button type="button" onClick={() => mutateAudit()} className="text-xs underline">
            Refresh
          </button>
        </div>
        {!audit || audit.length === 0 ? (
          <p className="text-sm text-zinc-600 dark:text-zinc-400">
            Nothing yet. Changes and refused requests made with a key are listed here.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
            <table className="w-full text-xs">
              <thead className="text-left text-zinc-600 dark:text-zinc-400">
                <tr>
                  <th className="px-3 py-2 font-medium">When</th>
                  <th className="px-3 py-2 font-medium">Key</th>
                  <th className="px-3 py-2 font-medium">Request</th>
                  <th className="px-3 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody>
                {audit.map((a) => (
                  <tr key={a.id} className="border-t border-zinc-200 dark:border-zinc-800">
                    <td className="px-3 py-1.5 whitespace-nowrap">{when(a.ts)}</td>
                    <td className="px-3 py-1.5">{a.key_name || "unknown"}</td>
                    <td className="px-3 py-1.5 font-mono">
                      {a.method} {a.path}
                    </td>
                    <td className="px-3 py-1.5">{a.status >= 400 ? `refused (${a.status})` : "done"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ConfirmDialog
        open={revoking !== null}
        title={revoking ? `Revoke “${revoking.name}”?` : ""}
        confirmLabel="Revoke key"
        danger
        busy={busy}
        onConfirm={doRevoke}
        onCancel={() => setRevoking(null)}
      >
        Anything using this key stops working immediately. This cannot be undone.
      </ConfirmDialog>

      <ConfirmDialog
        open={rotating !== null}
        title={rotating ? `Replace “${rotating.name}”?` : ""}
        confirmLabel="Replace key"
        busy={busy || !rotatePw}
        onConfirm={doRotate}
        onCancel={() => {
          setRotating(null);
          setRotatePw("");
        }}
      >
        <p>
          A new key with the same name and permissions is made and shown once. The old key stops working
          immediately, so update whatever uses it.
        </p>
        <label htmlFor="rotate-password" className="sr-only">
          Your password
        </label>
        <input
          id="rotate-password"
          type="password"
          autoComplete="current-password"
          value={rotatePw}
          onChange={(e) => setRotatePw(e.target.value)}
          placeholder="Your password, to confirm"
          className={`${field} mt-3 w-full`}
        />
      </ConfirmDialog>
    </div>
  );
}
