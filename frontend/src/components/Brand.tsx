import Link from "next/link";
import { ChatIcon } from "@/components/icons";

/** The Watify mark and name, used in the top bar. */
export default function Brand({ href }: { href: string }) {
  return (
    <Link href={href} className="flex items-center gap-2 mr-4 font-semibold tracking-tight">
      <span className="grid h-8 w-8 place-items-center rounded-lg bg-emerald-700 text-white shadow-sm">
        <ChatIcon className="h-[18px] w-[18px]" />
      </span>
      <span className="text-base">Watify</span>
    </Link>
  );
}
