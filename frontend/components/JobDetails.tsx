import { formatBytes, formatWhen } from "@/lib/format";
import type { Job } from "@/types/job";

export function JobDetails({ job }: { job: Job }) {
  const rows = [
    ["Grade", `Grade ${job.grade}`],
    ["Subject", job.subject],
    ["Chapter", job.chapter_name || "Detecting…"],
    ["PDF", job.filename],
    ["File size", formatBytes(job.size_bytes)],
    ["Pages", String(job.page_count || "—")],
    ["Job ID", job.job_id],
    ["Started", formatWhen(job.started_at)],
  ];
  return (
    <section className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
      <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-[#607086]">Job</h2>
      <dl className="mt-4 space-y-3">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs text-[#607086]">{label}</dt>
            <dd className="break-words text-sm font-medium">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
