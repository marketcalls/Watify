// Turn the backend's machine-readable attempt errors into sentences a person
// can act on. Unknown text is passed through unchanged.

export function friendlyError(raw: string | null | undefined): string {
  if (!raw) return "";
  const e = raw.trim();
  const l = e.toLowerCase();
  if (l === "no_consent") return "This person has no consent record and 'require consent' is on, so it was skipped.";
  if (l === "opted_out") return "This number is on the do-not-message list, so it was skipped.";
  if (l === "rejected") return "You rejected this send. Nothing was sent.";
  if (l === "cancelled") return "The job was cancelled before this message went out.";
  if (l === "schedule_passed") return "The scheduled time passed before it was approved. Nothing was sent.";
  if (l.startsWith("daily_cap")) return "The 24-hour sending limit was reached, so this was not sent.";
  if (l.startsWith("send_timeout"))
    return "WhatsApp did not answer in time. The message may still arrive, so check before sending it again.";
  if (l.includes("relink_needed"))
    return "WhatsApp had unlinked this device, so nothing could be sent. Scan a new QR code on the Connect page, then send again.";
  if (l.includes("manual_disconnect"))
    return "WhatsApp was switched off with Disconnect when this was due. Press Connect, then send again.";
  if (l.startsWith("wa_not_ready"))
    return "WhatsApp was not connected when this was due. Reconnect on the Connect page and send again.";
  if (l.startsWith("interrupted") && l.includes("nothing was sent"))
    return "The app stopped before this message was attempted. Nothing was sent, so it is safe to resend.";
  if (l.startsWith("interrupted"))
    return "The app stopped before this was confirmed. It may or may not have been sent.";
  if (l.startsWith("job_aborted"))
    return "The send stopped because of an internal error. This message was not sent.";
  if (l.includes("not on whatsapp")) return "This number is not on WhatsApp.";
  return e;
}
