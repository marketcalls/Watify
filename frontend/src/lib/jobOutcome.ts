import type { SendJobRead } from "@/lib/api";

// What a finished job should be called. WhatsApp "accepting" a message is not
// delivery, and a job where only some messages were accepted is neither a clean
// success nor a plain failure. The backend sends `outcome`; older replies lack it.
export type Badge = { tone: string; label: string; hint?: string };

export function jobBadge(job: Pick<SendJobRead, "status" | "outcome">): Badge {
  switch (job.outcome) {
    case "partly_accepted":
      return {
        tone: "partly",
        label: "partly sent",
        hint: "Some messages were accepted by WhatsApp; others failed or got no answer. Open details to see who.",
      };
    case "unconfirmed":
      return {
        tone: "unconfirmed",
        label: "unconfirmed",
        hint: "WhatsApp gave no answer, so these messages may or may not have arrived. Check before sending again.",
      };
    case "none_accepted":
      return { tone: "failed", label: "failed", hint: "WhatsApp did not accept any message." };
    default:
      return { tone: job.status, label: job.status.replace(/_/g, " ") };
  }
}

// How many people a resend would reach, as a sentence for the confirmation.
export function resendSummary(failed: number, unconfirmed: number, includeUnconfirmed: boolean): string {
  const n = failed + (includeUnconfirmed ? unconfirmed : 0);
  const people = (k: number) => `${k} ${k === 1 ? "person" : "people"}`;
  return `This sends the same message again to ${people(n)}.`;
}
