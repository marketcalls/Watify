// Time-zone helpers for the Send page. The browser's zone is what a
// <input type="datetime-local"> means, so say so out loud.

export function localZoneName(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "your local time";
  } catch {
    return "your local time";
  }
}

/** "UTC+05:30" for the offset in force at `at`. */
export function utcOffsetLabel(at: Date = new Date()): string {
  const mins = -at.getTimezoneOffset();
  const sign = mins >= 0 ? "+" : "-";
  const abs = Math.abs(mins);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `UTC${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

/** "Asia/Calcutta (UTC+05:30)" */
export function zoneLabel(at: Date = new Date()): string {
  return `${localZoneName()} (${utcOffsetLabel(at)})`;
}

/** "Sat, 12 Dec 2026, 10:00 am GMT+5:30" */
export function formatWithZone(d: Date): string {
  try {
    return new Intl.DateTimeFormat(undefined, {
      weekday: "short",
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZoneName: "short",
    }).format(d);
  } catch {
    return d.toString();
  }
}
