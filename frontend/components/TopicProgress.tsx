import { statusLabel } from "@/lib/format";
import type { TopicProgress as Topic } from "@/types/job";

const dot: Record<string, string> = {
  completed: "bg-[#0f7a45]",
  in_progress: "bg-[#1d4e89]",
  pending: "bg-[#d0d5dd]",
  failed: "bg-[#b42318]",
  needs_revision: "bg-[#b54708]",
  skipped: "bg-[#98a2b3]",
};

export function TopicProgress({ topics, empty }: { topics: Topic[]; empty?: string }) {
  return (
    <section className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
      <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-[#607086]">This topic</h2>
      {topics.length === 0 ? (
        <p className="mt-4 text-sm leading-6 text-[#607086]">
          {empty || "Topics appear here after the chapter is analysed. They come from the uploaded PDF."}
        </p>
      ) : (
        <ul className="mt-4 divide-y divide-[#eef1f4]">
          {topics.map((topic) => (
            <li key={topic.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="font-medium">{topic.title}</p>
                <p className="text-sm capitalize text-[#607086]">
                  {statusLabel(topic.status)}
                  {topic.detail ? ` — ${topic.detail}` : ""}
                </p>
              </div>
              <div className="flex gap-1" aria-label="Topic stage progress">
                {(topic.stages.length ? topic.stages : Array.from({ length: 7 }, () => ({ status: "pending" }))).map((stage, index) => (
                  <span key={index} className={`h-2.5 w-2.5 rounded-full ${dot[stage.status] || dot.pending}`} />
                ))}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
