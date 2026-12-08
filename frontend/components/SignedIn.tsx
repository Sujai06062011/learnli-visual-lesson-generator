"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

export function SignedIn() {
  const router = useRouter();
  const [username, setUsername] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/session", { cache: "no-store" })
      .then((response) => response.json())
      .then((data: { username?: string | null }) => {
        if (!cancelled) setUsername(data.username || null);
      })
      .catch(() => {
        if (!cancelled) setUsername(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function logout() {
    await fetch("/api/auth/logout", { method: "POST" });
    router.push("/login");
    router.refresh();
  }

  if (username === undefined) {
    return <span className="text-sm text-[#607086]"> </span>;
  }

  if (!username) {
    return <p className="text-sm text-[#607086]">Internal chapter studio</p>;
  }

  return (
    <div className="flex items-center gap-3">
      <Link href="/activity" className="text-sm text-[#607086]">Activity</Link>
      <span className="max-w-40 truncate text-sm font-medium">{username}</span>
      <button type="button" onClick={() => void logout()} className="rounded-lg border border-[#d0d5dd] px-3 py-1.5 text-sm">
        Log out
      </button>
    </div>
  );
}
