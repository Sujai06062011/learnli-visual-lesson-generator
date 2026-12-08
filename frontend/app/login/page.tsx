"use client";

import { Suspense, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";

export default function LoginPage() {
  return (
    <Suspense fallback={<AppShell><p className="text-sm text-[#607086]">Loading sign-in…</p></AppShell>}>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const router = useRouter();
  const search = useSearchParams();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      setError(typeof data.detail === "string" ? data.detail : "Sign-in failed.");
      return;
    }
    router.push(search.get("next") || "/");
  }

  return (
    <AppShell>
      <form onSubmit={submit} className="mx-auto max-w-md rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold">Team sign-in</h1>
        <p className="mt-2 text-sm text-[#607086]">
          Sign in with the username and password from Activity. Until the first account exists, the shared team password still opens this page.
        </p>
        <label className="mt-5 block text-sm font-medium">
          Username
          <input
            type="text"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            className="mt-2 w-full rounded-xl border border-[#d0d5dd] px-3 py-2"
            autoComplete="username"
            maxLength={80}
          />
        </label>
        <label className="mt-4 block text-sm font-medium">
          Password
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-2 w-full rounded-xl border border-[#d0d5dd] px-3 py-2"
            autoComplete="current-password"
          />
        </label>
        {error ? <p className="mt-3 text-sm text-[#b42318]">{error}</p> : null}
        <button type="submit" className="mt-5 rounded-xl bg-[#123044] px-4 py-2 text-sm font-medium text-white">
          Sign in
        </button>
      </form>
    </AppShell>
  );
}
