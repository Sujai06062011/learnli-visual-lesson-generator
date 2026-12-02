import type { ReactNode } from "react";
import Link from "next/link";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-full bg-[#f3f5f8] text-[#142033]">
      <header className="border-b border-[#e4e8ee] bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4">
          <Link href="/" className="flex items-center gap-3">
            <span className="grid h-10 w-10 place-items-center rounded-xl bg-[#123044] text-sm font-semibold tracking-wide text-white">
              LI
            </span>
            <span>
              <span className="block text-[11px] font-semibold uppercase tracking-[0.18em] text-[#607086]">LearnLI</span>
              <span className="block text-lg font-semibold leading-tight">Visual Generator</span>
            </span>
          </Link>
          <p className="hidden text-sm text-[#607086] sm:block">Internal chapter studio</p>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8">{children}</main>
    </div>
  );
}
