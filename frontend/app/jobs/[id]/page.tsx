"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { JobDetails } from "@/components/JobDetails";
import { PipelineStages } from "@/components/PipelineStages";
import { ProgressTracker } from "@/components/ProgressTracker";
import { TopicProgress } from "@/components/TopicProgress";
import { UsagePanel } from "@/components/UsagePanel";
import { chapterDownloadUrl, cancelJob, getJob, retryJob } from "@/services/api";
import type { Job } from "@/types/job";

export default function JobPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const [retrying, setRetrying] = useState(false);
  const retryingRef = useRef(false);
  const live = ["running", "queued", "draft"].includes(job?.status ?? "draft");

  useEffect(() => {
    if (!live) return;
    let timer = 0;
    let stopped = false;
    async function tick() {
      try {
        const next = await getJob(id);
        if (stopped) return;
        if (retryingRef.current && next.status === "failed") {
          timer = window.setTimeout(tick, 1500);
          return;
        }
        setJob(next);
        setError("");
        if (["running", "queued", "draft"].includes(next.status)) {
          timer = window.setTimeout(tick, 1500);
        }
      } catch (reason) {
        if (stopped) return;
        const message = reason instanceof Error ? reason.message : "The job could not be loaded.";
        if (/\(50[234]\)/.test(message)) {
          setError("The status check timed out. The chapter is still being read.");
          timer = window.setTimeout(tick, 3000);
          return;
        }
        setError(message);
      }
    }
    void tick();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [id, live]);

  return (
    <AppShell>
      <div className="mb-5 flex items-center justify-between gap-3">
        <Link href="/" className="text-sm text-[#1d4e89]">
          Chapters
        </Link>
        {job?.download_ready ? (
          <Link href={`/jobs/${id}/results`} className="rounded-lg bg-[#123044] px-3 py-2 text-sm font-medium text-white">
            View results
          </Link>
        ) : null}
      </div>
      {error ? <p className="rounded-xl bg-[#fdecec] px-4 py-3 text-sm text-[#b42318]">{error}</p> : null}
      {!job && !error ? <p className="text-sm text-[#607086]">Loading the job…</p> : null}
      {job ? (
        <div className="grid gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
          <JobDetails job={job} />
          <div className="space-y-5">
            <ProgressTracker job={job} />
            <UsagePanel usage={job.usage} />
            {job.status === "ready" && job.topics.every((topic) => topic.status === "pending") ? (
              <div className="rounded-2xl border border-[#d6e4f5] bg-[#f4f8fc] p-4 text-sm leading-6 text-[#1d4e89]">
                The topics are on the chapter list. Generate one there.
                <Link href="/" className="mt-3 block font-medium">
                  Back to chapters
                </Link>
              </div>
            ) : null}
            {job.error ? (
              <div className="rounded-2xl border border-[#f3c7c3] bg-[#fff6f5] p-4">
                <p className="text-sm text-[#b42318]">{job.error}</p>
                {job.status === "failed" ? (
                  <button
                    type="button"
                    className="mt-3 rounded-lg border border-[#e4b4ae] px-3 py-1.5 text-sm disabled:opacity-60"
                    disabled={retrying}
                    onClick={() => {
                      retryingRef.current = true;
                      setRetrying(true);
                      setError("");
                      setJob({ ...job, status: "queued", error: null, eta_seconds: null });
                      retryJob(job.job_id)
                        .then((next) => {
                          retryingRef.current = false;
                          setJob(next);
                        })
                        .catch((reason) => {
                          retryingRef.current = false;
                          setError(reason instanceof Error ? reason.message : "Retry did not start.");
                          return getJob(job.job_id).then(setJob).catch(() => undefined);
                        })
                        .finally(() => setRetrying(false));
                    }}
                  >
                    {retrying ? "Retrying…" : "Retry this topic"}
                  </button>
                ) : null}
              </div>
            ) : null}
            {job.warnings?.length ? (
              <div className="rounded-2xl border border-[#f5d7a1] bg-[#fff8eb] p-4 text-sm text-[#8a4b08]">
                {job.warnings.slice(0, 6).map((warning) => (
                  <p key={warning.message}>{warning.message}</p>
                ))}
              </div>
            ) : null}
            <div className="grid gap-5 xl:grid-cols-2">
              <PipelineStages stages={job.stages} />
              <TopicProgress
                topics={job.topics.filter((topic) => topic.status !== "pending")}
                empty="This page follows the topic you started. The other topics stay on the chapter list."
              />
            </div>
            <section className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
              <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-[#607086]">Activity</h2>
              <ul className="mt-3 space-y-2 text-sm text-[#344054]">
                {job.events.length === 0 ? <li>Waiting for the first completed step.</li> : null}
                {job.events.map((event) => (
                  <li key={event.id}>{event.message}</li>
                ))}
              </ul>
              <div className="mt-4 flex flex-wrap gap-2">
                {["running", "queued"].includes(job.status) ? (
                  <button type="button" className="rounded-lg border border-[#d0d5dd] px-3 py-1.5 text-sm" onClick={() => cancelJob(job.job_id).then(setJob)}>
                    Cancel
                  </button>
                ) : null}
                {job.download_ready ? (
                  <a className="rounded-lg border border-[#d0d5dd] px-3 py-1.5 text-sm" href={chapterDownloadUrl(job.job_id)}>
                    Download chapter ZIP
                  </a>
                ) : null}
              </div>
            </section>
          </div>
        </div>
      ) : null}
    </AppShell>
  );
}
