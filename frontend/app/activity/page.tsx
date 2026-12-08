"use client";

import { FormEvent, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";

type Person = {
  id: string;
  username: string;
  active: boolean;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
};

type SignIn = { username: string; success: boolean; created_at: string };

type Run = {
  id: string;
  job_id: string;
  username: string;
  grade: string;
  subject: string;
  chapter_name: string;
  topic_label: string;
  action: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
};

type Activity = { enabled: boolean; users: Person[]; sign_ins: SignIn[]; runs: Run[] };

export default function ActivityPage() {
  const [activity, setActivity] = useState<Activity | null>(null);
  const [error, setError] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState("");
  const [saving, setSaving] = useState(false);

  function load() {
    return fetch("/api/accounts/activity", { cache: "no-store" })
      .then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The activity record could not be loaded.");
        setActivity(data);
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "The activity record could not be loaded."));
  }

  useEffect(() => {
    void load();
  }, []);

  async function addUser(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    setError("");
    setSaving(true);
    try {
      const response = await fetch("/api/accounts/users", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The account could not be created.");
      setUsername("");
      setPassword("");
      setNotice(`${data.username} can sign in now.`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The account could not be created.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">Team</p>
          <h1 className="mt-2 text-2xl font-semibold">Who signed in, and what they ran</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[#607086]">
            Each account has its own username and password. A job keeps the person who started it, and the tokens from the OpenAI calls in that run.
          </p>
          {error ? <p className="mt-4 text-sm text-[#b42318]">{error}</p> : null}
          {!activity && !error ? <p className="mt-4 text-sm text-[#607086]">Loading the record…</p> : null}
          {activity && !activity.enabled ? (
            <p className="mt-4 text-sm leading-6 text-[#1d4e89]">
              The account tables are not in Supabase yet. Paste supabase/accounts.sql into the SQL editor, then add the first username here or set AUTH_BOOTSTRAP_USERNAME and AUTH_BOOTSTRAP_PASSWORD on the API.
            </p>
          ) : null}
        </section>
        {activity?.enabled ? (
          <>
            <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
              <h2 className="text-lg font-semibold">Accounts</h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="text-xs uppercase tracking-wide text-[#607086]">
                    <tr>
                      <th className="py-2 pr-4 font-semibold">Username</th>
                      <th className="py-2 pr-4 font-semibold">Input tokens</th>
                      <th className="py-2 pr-4 font-semibold">Output tokens</th>
                      <th className="py-2 font-semibold">Cost</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activity.users.map((person) => (
                      <tr key={person.id} className="border-t border-[#e4e8ee]">
                        <td className="py-3 pr-4 font-medium">{person.username}{person.active ? "" : " (inactive)"}</td>
                        <td className="py-3 pr-4">{person.input_tokens.toLocaleString("en-IN")}</td>
                        <td className="py-3 pr-4">{person.output_tokens.toLocaleString("en-IN")}</td>
                        <td className="py-3">${person.cost_usd.toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {activity.users.length === 0 ? <p className="mt-3 text-sm text-[#607086]">No accounts yet.</p> : null}
              </div>
            </section>
            <section className="grid gap-6 lg:grid-cols-2">
              <div className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
                <h2 className="text-lg font-semibold">Sign-ins</h2>
                <ul className="mt-4 space-y-3">
                  {activity.sign_ins.map((item, index) => (
                    <li key={`${item.created_at}-${index}`} className="flex items-baseline justify-between gap-3 text-sm">
                      <span>
                        <span className="font-medium">{item.username}</span>
                        <span className="text-[#607086]"> {item.success ? "signed in" : "was rejected"}</span>
                      </span>
                      <time className="shrink-0 text-xs text-[#607086]">{when(item.created_at)}</time>
                    </li>
                  ))}
                </ul>
                {activity.sign_ins.length === 0 ? <p className="mt-3 text-sm text-[#607086]">No sign-ins yet.</p> : null}
              </div>
              <div className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
                <h2 className="text-lg font-semibold">Jobs</h2>
                <ul className="mt-4 space-y-4">
                  {activity.runs.map((run) => (
                    <li key={run.id} className="text-sm">
                      <p className="font-medium">{run.username || "Unknown"} · {run.action}</p>
                      <p className="mt-1 text-[#607086]">
                        Grade {run.grade} {run.subject} {run.chapter_name}
                        {run.topic_label ? ` · ${run.topic_label}` : ""}
                      </p>
                      <p className="mt-1 text-xs text-[#607086]">
                        {run.status} · {run.input_tokens.toLocaleString("en-IN")} in / {run.output_tokens.toLocaleString("en-IN")} out · ${run.cost_usd.toFixed(2)} · {when(run.started_at)}
                      </p>
                    </li>
                  ))}
                </ul>
                {activity.runs.length === 0 ? <p className="mt-3 text-sm text-[#607086]">No jobs have been recorded yet.</p> : null}
              </div>
            </section>
          </>
        ) : null}
        <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
          <h2 className="text-lg font-semibold">Add a teammate</h2>
          <p className="mt-2 text-sm leading-6 text-[#607086]">They sign in with this username and password. The password is stored as a hash.</p>
          <form onSubmit={addUser} className="mt-4 grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-medium">
              Username
              <input value={username} onChange={(event) => setUsername(event.target.value)} className="mt-2 w-full rounded-xl border border-[#d0d5dd] px-3 py-2" autoComplete="off" />
            </label>
            <label className="block text-sm font-medium">
              Password
              <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} className="mt-2 w-full rounded-xl border border-[#d0d5dd] px-3 py-2" autoComplete="new-password" />
            </label>
            <div className="sm:col-span-2">
              <button type="submit" disabled={saving} className="rounded-xl bg-[#123044] px-4 py-2 text-sm font-medium text-white disabled:opacity-40">
                {saving ? "Saving…" : "Create account"}
              </button>
              {notice ? <p className="mt-3 text-sm text-[#1d4e89]">{notice}</p> : null}
            </div>
          </form>
        </section>
      </div>
    </AppShell>
  );
}

function when(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });
}
