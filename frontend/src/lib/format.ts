// Display helpers: people read "+91 98765 43210" and "2 hours ago", not "919876543210" and an ISO stamp.

/** "919876543210" or "+919876543210" -> "+91 98765 43210". Other countries: "+" and the digits in groups. */
export function formatPhone(raw: string | null | undefined): string {
  if (!raw) return "";
  const d = raw.replace(/\D/g, "");
  if (d.length === 12 && d.startsWith("91")) return `+91 ${d.slice(2, 7)} ${d.slice(7)}`;
  if (d.length < 8) return raw;
  return `+${d.slice(0, d.length - 10)} ${d.slice(-10, -5)} ${d.slice(-5)}`.replace("+ ", "+");
}

/** "just now", "5 min ago", "3 hours ago", "yesterday", "4 days ago", or the date. Future times: "in 2 hours". */
export function timeAgo(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "";
  const s = Math.round((now - t) / 1000);
  const abs = Math.abs(s);
  const unit = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
  let text: string;
  if (abs < 45) return "just now";
  if (abs < 3600) text = unit(Math.round(abs / 60), "min");
  else if (abs < 86400) text = unit(Math.round(abs / 3600), "hour");
  else if (abs < 86400 * 2 && s > 0) return "yesterday";
  else if (abs < 86400 * 14) text = unit(Math.round(abs / 86400), "day");
  else return new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  return s >= 0 ? `${text} ago` : `in ${text}`;
}

/** Up to two initials for an avatar. */
export function initials(name: string): string {
  const parts = name.replace(/[^\p{L}\p{N}\s]/gu, "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}
