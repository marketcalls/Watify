import { mutate } from "swr";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, message: string, body: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

async function parseBody(res: Response): Promise<unknown> {
  const ct = res.headers.get("content-type") ?? "";
  if (ct.includes("application/json")) {
    try {
      return await res.json();
    } catch {
      return null;
    }
  }
  try {
    return await res.text();
  } catch {
    return null;
  }
}

// Shown when the backend does not answer at all, instead of the browser's "Failed to fetch".
export const UNREACHABLE =
  "Cannot reach the Watify server. It may be stopped or restarting. Please try again in a moment.";

export function isUnreachable(e: unknown): boolean {
  return e instanceof ApiError && e.status === 0;
}

// The sign-in cookie lasts 15 minutes; a longer-lived one renews it. Ask for a new one (once at a time,
// even if several requests fail together), so a page left open does not suddenly stop working.
let refreshing: Promise<boolean> | null = null;
function renewSignIn(): Promise<boolean> {
  if (!refreshing) {
    refreshing = fetch(`${API_BASE}/api/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { "X-Requested-With": "XMLHttpRequest" },
    })
      .then((r) => r.ok)
      .catch(() => false)
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const url = path.startsWith("http") ? path : `${API_BASE}${path}`;
  const send = () =>
    fetch(url, {
    ...init,
    // TKT-0034: cross-origin (3000 -> 8000) so cookies are not sent
    // by default. The backend auth gate (TKT-0025) requires the
    // watify_session cookie set by /api/auth/login on every protected
    // /api/* call; without "include" every dashboard read silently
    // 401s. Backend CORSMiddleware already sets allow_credentials=True.
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      // TKT-0032: CSRF defense-in-depth. The backend CSRFMiddleware
      // requires either this custom header (which simple HTML forms
      // cannot set) or a same-origin Origin header on POST/PATCH/
      // PUT/DELETE under /api/*. Setting it here means every browser
      // call from our frontend passes the gate; cross-site forged
      // requests cannot.
      "X-Requested-With": "XMLHttpRequest",
      ...(init?.headers ?? {}),
    },
  });
  let res: Response;
  try {
    res = await send();
  } catch {
    // fetch only throws when no answer came back at all (server stopped, restarting or offline).
    throw new ApiError(0, UNREACHABLE, null);
  }
  if (res.status === 401 && !path.startsWith("/api/auth/") && (await renewSignIn())) {
    res = await send();
  }
  if (res.status === 401 && !path.startsWith("/api/auth/")) {
    // The sign-in expired while the page was open. Tell the auth cache, so the
    // page's route guard sends the user to the sign-in page, instead of the
    // action failing with a vague error.
    void mutate("/api/auth/me", null, { revalidate: false });
  }
  if (!res.ok) {
    const body = await parseBody(res);
    let message =
      typeof body === "object" && body && "error" in body
        ? String((body as { error: unknown }).error)
        : `HTTP ${res.status}`;
    // A refused value comes as error "validation_error" with a sentence in `detail`: show the sentence.
    if (res.status === 422 && typeof body === "object" && body) {
      const d = (body as { detail?: unknown }).detail;
      if (typeof d === "string" && d) message = d;
    }
    // "Busy" and "storage" errors come with a plain sentence that says to try again: show that, never the code.
    if (res.status === 503 || res.status === 429) {
      const detail = typeof body === "object" && body ? (body as { detail?: unknown }).detail : null;
      message =
        typeof detail === "string" && detail
          ? detail
          : res.status === 503
            ? "The server is busy or cannot save right now. Nothing was changed; please try again in a moment."
            : "Too many requests. Please wait a moment and try again.";
    }
    throw new ApiError(res.status, message, body);
  }
  return (await parseBody(res)) as T;
}

export const api = {
  get: <T>(path: string) => apiFetch<T>(path, { method: "GET" }),
  post: <T>(path: string, body?: unknown) =>
    apiFetch<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  patch: <T>(path: string, body?: unknown) =>
    apiFetch<T>(path, {
      method: "PATCH",
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  del: <T>(path: string) => apiFetch<T>(path, { method: "DELETE" }),
};

export type Health = {
  ok: boolean;
  service: string;
  version: string;
  app_fingerprint: string | null;
  // TKT-0046: true once the single admin is registered, false before,
  // null when auth is unconfigured (app_secret empty in dev mode).
  registered: boolean | null;
};

export type AuthAck = {
  ok: true;
  username: string;
};

export type MeResponse = {
  username: string;
  created_at: string;
};

export type ProfileUpdate = {
  current_password: string;
  new_username?: string;
  new_password?: string;
};

export const auth = {
  login: (username: string, password: string) =>
    api.post<AuthAck>("/api/auth/login", { username, password }),
  register: (username: string, password: string) =>
    api.post<AuthAck>("/api/auth/register", { username, password }),
  logout: () => api.post<{ ok: true }>("/api/auth/logout"),
  me: () => api.get<MeResponse>("/api/auth/me"),
  updateProfile: (body: ProfileUpdate) => api.patch<AuthAck>("/api/auth/profile", body),
};

// TKT-0016: `paired` reserved for post-handshake pre-sync state; the
// backend currently collapses to `ready` because wars 0.1.3 has no
// separate sync-complete signal. Frontend treats `paired` like `ready`.
export type WaPhase = "disconnected" | "pairing" | "paired" | "ready" | "error";

export type WaState = {
  state: WaPhase;
  qr_data_url: string | null;
  // TKT-0014: 8-char pair-code populated when the operator opted into
  // pair-code mode by passing a phone to /api/wa/connect.
  pair_code: string | null;
  owner_phone: string | null;
  last_error: string | null;
  last_event_at: string | null;
  // A linked device is saved: the app reconnects by itself after a restart.
  session_saved?: boolean;
  // Connection health: the link dropped when nobody asked it to.
  link_lost?: boolean;
  lost_since?: string | null;
  problem_code?: "link_lost" | "relink_needed" | null;
  problem?: string | null;
};

export type WaSendResult = {
  queued: boolean;
  target: "self" | "number";
  phone_redacted: string | null;
};

export type ApiKeyRead = {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
};
export type ApiKeyCreated = ApiKeyRead & { secret: string };
export type ScopeInfo = { name: string; description: string; available: boolean; default: boolean };
export type AuditRow = {
  id: number;
  ts: string;
  key_id: number | null;
  key_name: string;
  method: string;
  path: string;
  scope: string | null;
  status: number;
  ip: string;
};

export const apiKeys = {
  list: () => api.get<ApiKeyRead[]>("/api/keys"),
  scopes: () => api.get<ScopeInfo[]>("/api/keys/scopes"),
  create: (b: { name: string; scopes: string[]; expires_in_days: number | null }) =>
    api.post<ApiKeyCreated>("/api/keys", b),
  rotate: (id: number) => api.post<ApiKeyCreated>(`/api/keys/${id}/rotate`, {}),
  revoke: (id: number) => api.del<void>(`/api/keys/${id}`),
  audit: () => api.get<AuditRow[]>("/api/audit?limit=50"),
};

export const wa = {
  state: () => api.get<WaState>("/api/wa/state"),
  // TKT-0014 / TKT-0035: when `phone` is given, wars uses its pair-code
  // path (operator types an 8-char code on the phone). Empty -> QR flow.
  connect: (phone?: string) => api.post<WaState>("/api/wa/connect", phone ? { phone } : {}),
  disconnect: () => api.post<WaState>("/api/wa/disconnect"),
  // TKT-0053: full session wipe. Drops the encrypted wa_session blob
  // and the legacy whatsapp.db files; next connect requires re-scan.
  unlink: () => api.post<WaState>("/api/wa/unlink"),
  // Send a test message to the linked-device's own number to verify the
  // session can dispatch end-to-end. Rate-limited 15/min on the backend.
  testSelf: (text: string) => api.post<WaSendResult>("/api/wa/test/self", { text }),
};

export type ContactRead = {
  id: number;
  group_id: number;
  name: string;
  phone_e164: string;
  created_at: string;
  consent_source: string;
  consent_at: string | null;
  consent_note: string;
};

export const CONSENT_LABELS: Record<string, string> = {
  signup_form: "Sign-up form",
  in_person: "In person",
  phone_call: "Phone call",
  existing_customer: "Existing customer",
  whatsapp_inquiry: "Asked on WhatsApp",
  imported_with_consent: "Imported with consent",
  other: "Other",
};

export type ContactSearchHit = ContactRead & { group_name: string };

export type FriendGroupRead = {
  id: number;
  name: string;
  created_at: string;
  contact_count: number;
  consent_missing: number;
};

export type FriendGroupDetail = {
  id: number;
  name: string;
  created_at: string;
  contacts: ContactRead[];
};

export type BulkContactsResponse = {
  inserted: ContactRead[];
  skipped: ContactRead[];
};

export type BulkRejectedReason = { index: number; reason: string };

export const groups = {
  list: () => api.get<FriendGroupRead[]>("/api/groups"),
  get: (id: number) => api.get<FriendGroupDetail>(`/api/groups/${id}`),
  create: (name: string) => api.post<FriendGroupRead>("/api/groups", { name }),
  rename: (id: number, name: string) => api.patch<FriendGroupRead>(`/api/groups/${id}`, { name }),
  remove: (id: number) => api.del<void>(`/api/groups/${id}`),
  addContact: (id: number, name: string, phone: string, consent_source?: string) =>
    api.post<ContactRead>(`/api/groups/${id}/contacts`, consent_source ? { name, phone, consent_source } : { name, phone }),
  removeContact: (id: number, contactId: number) =>
    api.del<void>(`/api/groups/${id}/contacts/${contactId}`),
  bulkAddContacts: (id: number, contacts: { name: string; phone: string }[]) =>
    api.post<BulkContactsResponse>(`/api/groups/${id}/contacts/bulk`, { contacts }),
};

export const contacts = {
  search: (q: string) => api.get<ContactSearchHit[]>(`/api/contacts?q=${encodeURIComponent(q)}`),
};

export const GROUP_MAX = 20;
export const DEFAULT_MIN_DELAY_S = 3;
export const DEFAULT_MAX_DELAY_S = 30;
export const MAX_DELAY_S = 300;

export type JobStatus = "pending" | "scheduled" | "running" | "completed" | "failed" | "cancelled" | "missed" | "awaiting_approval";

export type AttemptStatus = "pending" | "sent" | "failed" | "skipped" | "unconfirmed";

export type JobCounts = {
  total: number;
  pending: number;
  sent: number;
  failed: number;
  skipped?: number;
  // No answer from WhatsApp, or the app stopped mid-send: may or may not have arrived.
  unconfirmed?: number;
};

export type SendJobRead = {
  id: number;
  group_id: number;
  group_name: string;
  // The group has since been deleted; group_name is the name it had.
  group_deleted?: boolean;
  message_preview: string;
  status: JobStatus;
  scheduled_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  min_delay_s: number;
  max_delay_s: number;
  created_at: string;
  counts: JobCounts;
  api_key_name?: string | null;
  approved_at?: string | null;
  outcome?: "all_accepted" | "partly_accepted" | "none_accepted" | "unconfirmed" | "nothing_sent" | null;
  // For a resend: the job whose failed recipients this one retries.
  resend_of?: number | null;
};

export type SendAttemptRead = {
  id: number;
  contact_id: number;
  contact_name: string;
  contact_phone_redacted: string;
  status: AttemptStatus;
  sent_at: string | null;
  error: string | null;
  message_id?: string | null;
};

export type SendJobDetail = SendJobRead & {
  message: string;
  attempts: SendAttemptRead[];
  resendable?: { failed: number; unconfirmed: number };
};

export type SendRequest = {
  group_id: number;
  message: string;
  schedule: string; // "now" or ISO 8601
  min_delay_s: number;
  max_delay_s: number;
};

export type JobsSummary = { sent_24h: number; jobs_24h: number; jobs_since: number | null };

export const jobs = {
  list: () => api.get<SendJobRead[]>("/api/jobs"),
  /** Exact counts from the database (the list is capped). `since` is a zone-aware time, e.g. the start of today. */
  summary: (since?: string) =>
    api.get<JobsSummary>(`/api/jobs/summary${since ? `?since=${encodeURIComponent(since)}` : ""}`),
  get: (id: number) => api.get<SendJobDetail>(`/api/jobs/${id}`),
  create: (body: SendRequest) => api.post<SendJobRead>("/api/send", body),
  cancel: (id: number) => api.del<void>(`/api/jobs/${id}`),
  approve: (id: number) => api.post<SendJobRead>(`/api/jobs/${id}/approve`),
  reject: (id: number) => api.post<SendJobRead>(`/api/jobs/${id}/reject`),
  resend: (id: number, includeUnconfirmed = false) =>
    api.post<SendJobRead>(`/api/jobs/${id}/resend`, { include_unconfirmed: includeUnconfirmed }),
};
