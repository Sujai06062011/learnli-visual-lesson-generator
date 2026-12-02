"use client";

import { useState } from "react";
import { generateTopics } from "@/services/api";
import type { Job } from "@/types/job";

export function TopicPicker({ job, onJob }: { job: Job; onJob: (job: Job) => void }) {
  const open = job.topics.filter((topic) => topic.status !== "completed");
  const [chosen, setChosen] = useState<string[]>(() => open.map((topic) => topic.id));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (open.length === 0 || !["ready", "failed"].includes(job.status)) return null;

  function toggle(id: string) {
    setChosen((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
  }

  async function run(ids: string[]) {
    setBusy(true);
    setError("");
    try {
      onJob(await generateTopics(job.job_id, ids));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The topics could not be started.");
      setBusy(false);
    }
  }

  return (
    <section className="rounded-2xl border border-[#d6e4f5] bg-[#f4f8fc] p-5 shadow-sm">
      <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-[#1d4e89]">Choose topics</h2>
      <p className="mt-2 text-sm leading-6 text-[#344054]">
        Topics run one at a time. Inside a topic, the nine pictures are requested together. A finished topic stays on the list and is not generated again.
      </p>
      <ul className="mt-4 space-y-2">
        {job.topics.map((topic) => {
          const done = topic.status === "completed";
          return (
            <li key={topic.id}>
              <label className={`flex items-start gap-3 rounded-xl bg-white px-3 py-2 text-sm ${done ? "text-[#8090a3]" : ""}`}>
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={done || chosen.includes(topic.id)}
                  disabled={done || busy}
                  onChange={() => toggle(topic.id)}
                />
                <span>
                  <span className="font-medium">{topic.title}</span>
                  {done ? <span className="mt-0.5 block text-xs">Already generated</span> : null}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {error ? <p className="mt-3 text-sm text-[#b42318]">{error}</p> : null}
      <div className="mt-4 flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy || chosen.length === 0}
          onClick={() => void run(chosen)}
          className="rounded-lg bg-[#123044] px-3 py-2 text-sm font-medium text-white disabled:opacity-40"
        >
          {busy ? "Starting…" : chosen.length === open.length ? "Run all" : `Run selected (${chosen.length})`}
        </button>
        {chosen.length !== open.length ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => void run(open.map((topic) => topic.id))}
            className="rounded-lg border border-[#d0d5dd] bg-white px-3 py-2 text-sm"
          >
            Run all {open.length}
          </button>
        ) : null}
      </div>
    </section>
  );
}
