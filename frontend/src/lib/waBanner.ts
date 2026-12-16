import type { WaState } from "@/lib/api";

export type Banner = { tone: "warn" | "error"; text: string; cta?: { label: string; href: string } };

// What to tell the signed-in owner about the WhatsApp link, or null when all is well.
export function bannerFor(wa: WaState | undefined | null): Banner | null {
  if (!wa) return null;
  if (wa.problem_code === "relink_needed")
    return {
      tone: "error",
      text: wa.problem ?? "WhatsApp unlinked this device. Scan a new QR code; messages fail until you do.",
      cta: { label: "Re-link on the Connect page", href: "/connect" },
    };
  if (wa.problem_code === "link_lost")
    return {
      tone: "warn",
      text: wa.problem ?? "WhatsApp disconnected unexpectedly. Watify is trying to reconnect.",
      cta: { label: "Open the Connect page", href: "/connect" },
    };
  return null;
}
