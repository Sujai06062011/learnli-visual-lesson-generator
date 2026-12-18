import { formatEta } from "@/lib/format";
import type { Job } from "@/types/job";

export function ProgressTracker({ job }: { job: Job }) {
  const percent = Math.max(0, Math.min(100, job.percentage || 0));
  const running = job.status === "running" || job.status === "queued";
  const eta = running ? formatEta(job.eta_seconds) : null;
  return (
    <section className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Generation progress</h2>
          <p className="mt-1 text-sm text-[#607086]">
            Current stage: <span className="font-medium text-[#142033]">{job.current_stage_name || "Waiting"}</span>
          </p>
          {job.current_topic ? <p className="mt-1 text-sm text-[#1d4e89]">Topic: {job.current_topic}</p> : null}
          {job.status === "failed" ? <p className="mt-1 text-sm text-[#b42318]">This step stopped.</p> : null}
          {job.stages.find((stage) => stage.status === "in_progress")?.detail ? (
            <p className="mt-1 text-sm text-[#344054]">
              {job.stages.find((stage) => stage.status === "in_progress")?.detail}
            </p>
          ) : null}
        </div>
        <div className="text-right">
          <p className="text-3xl font-semibold tabular-nums">{Math.round(percent)}%</p>
          {eta ? <p className="text-xs text-[#607086]">{eta} remaining</p> : null}
        </div>
      </div>
      <div className="mt-4 h-2.5 overflow-hidden rounded-full bg-[#e7ebf0]" aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} role="progressbar">
        <div className="h-full rounded-full bg-[#1d4e89] transition-[width] duration-500" style={{ width: `${percent}%` }} />
      </div>
    </section>
  );
}
