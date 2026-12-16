"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import Brand from "@/components/Brand";
import ThemeToggle from "@/components/ThemeToggle";
import WaPill from "@/components/WaPill";
import { useAuth } from "@/hooks/useAuth";
import { useHealth } from "@/hooks/useHealth";

const links = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/connect", label: "Connect" },
  { href: "/groups", label: "Groups" },
  { href: "/send", label: "Send" },
  { href: "/history", label: "History" },
  { href: "/api-keys", label: "API keys" },
];

export default function TopNav() {
  const { user, isLoading, logout } = useAuth();
  const { health } = useHealth();
  // TKT-0046: hide Get started once the single admin is registered.
  const registered = health?.registered === true;
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);

  // Close the phone menu after navigating.
  // biome-ignore lint/correctness/useExhaustiveDependencies: close on route change only
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  const linkClass = (href: string) =>
    `px-3 py-1.5 rounded-md transition ${
      pathname === href || pathname?.startsWith(`${href}/`)
        ? "bg-emerald-50 dark:bg-emerald-950/60 font-medium text-emerald-800 dark:text-emerald-300"
        : "text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-900"
    }`;

  async function onLogout() {
    setSigningOut(true);
    try {
      await logout();
      router.push("/");
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <header className="sticky top-0 z-40 border-b border-zinc-200 dark:border-zinc-800 bg-white/85 dark:bg-zinc-950/85 backdrop-blur">
      <nav
        aria-label="Main navigation"
        className="mx-auto max-w-6xl flex items-center gap-1 px-4 h-14"
      >
        <Brand href={user ? "/dashboard" : "/"} />

        {isLoading ? (
          // Loading: brand only, no links. Avoids flash-of-wrong-state
          // on first paint while SWR resolves /api/auth/me.
          <span aria-hidden className="flex-1" />
        ) : user ? (
          <>
            <ul className="hidden md:flex items-center gap-1 text-sm">
              {links.map((l) => (
                <li key={l.href}>
                  <Link
                    href={l.href}
                    aria-current={pathname === l.href ? "page" : undefined}
                    className={linkClass(l.href)}
                  >
                    {l.label}
                  </Link>
                </li>
              ))}
            </ul>
            <div className="ml-auto flex items-center gap-2 sm:gap-3 text-sm">
              <WaPill />
              <ThemeToggle />
              <Link
                href="/profile"
                className="hidden lg:inline text-zinc-600 dark:text-zinc-400 hover:text-zinc-900 dark:hover:text-zinc-100 underline-offset-4 hover:underline"
                title="Profile settings"
              >
                {user.username}
              </Link>
              <button
                type="button"
                onClick={onLogout}
                disabled={signingOut}
                className="px-3 py-1.5 rounded-md text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-900 transition disabled:opacity-50"
              >
                {signingOut ? "Signing out..." : "Logout"}
              </button>
              <button
                type="button"
                className="md:hidden px-3 py-1.5 rounded-md border border-zinc-300 dark:border-zinc-700"
                aria-expanded={menuOpen}
                aria-controls="mobile-menu"
                onClick={() => setMenuOpen((v) => !v)}
              >
                {menuOpen ? "Close" : "Menu"}
              </button>
            </div>
          </>
        ) : (
          <div className="ml-auto flex items-center gap-2 text-sm">
            <ThemeToggle />
            <Link
              href="/login"
              className="px-3 py-1.5 rounded-md text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-900 transition"
            >
              Sign in
            </Link>
            {!registered ? (
              <Link
                href="/register"
                className="rounded bg-zinc-900 dark:bg-zinc-100 text-zinc-50 dark:text-zinc-900 px-3 py-1.5 text-sm font-medium"
              >
                Get started
              </Link>
            ) : null}
          </div>
        )}
      </nav>
      {user && menuOpen && (
        <ul
          id="mobile-menu"
          className="md:hidden border-t border-zinc-200 dark:border-zinc-800 px-4 py-2 text-sm space-y-1"
        >
          {[...links, { href: "/profile", label: `Profile (${user.username})` }].map((l) => (
            <li key={l.href}>
              <Link
                href={l.href}
                aria-current={pathname === l.href ? "page" : undefined}
                className={`block ${linkClass(l.href)}`}
              >
                {l.label}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </header>
  );
}
