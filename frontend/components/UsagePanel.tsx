import { formatDuration, formatUsd } from "@/lib/format";
import type { Usage } from "@/types/job";

export function UsagePanel({ usage }: { usage?: Usage | null }) {
  if (!usage || (usage.input_tokens === 0 && usage.output_tokens === 0)) return null;
  const time = usage.topics.reduce((sum, topic) => sum + (topic.elapsed_seconds || 0), 0);
  const rows = [...usage.topics, { title: "Total", ...usage, elapsed_seconds: time }];
  return (
    <section className="overflow-hidden rounded-2xl border border-[#e4e8ee] bg-white shadow-sm">
      <div className="border-b border-[#eef1f4] px-5 py-4">
        <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-[#607086]">Tokens, time, and cost</h2>
        <p className="mt-1 text-sm text-[#607086]">Time is how long that topic took, from its first step to its last. Cost uses your Standard rates per million tokens.</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-left text-sm">
          <thead className="text-xs uppercase tracking-wide text-[#607086]">
            <tr>
              <th className="px-5 py-3 font-medium">Topic</th>
              <th className="px-3 py-3 font-medium">Input</th>
              <th className="px-3 py-3 font-medium">Output</th>
              <th className="px-3 py-3 font-medium">Time</th>
              <th className="px-5 py-3 font-medium">Cost</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.title} className={row.title === "Total" ? "border-t border-[#e4e8ee] font-medium" : "border-t border-[#eef1f4]"}>
                <td className="px-5 py-3">{row.title}</td>
                <td className="px-3 py-3">{row.input_tokens.toLocaleString("en-US")}</td>
                <td className="px-3 py-3">{row.output_tokens.toLocaleString("en-US")}</td>
                <td className="px-3 py-3">{formatDuration(row.elapsed_seconds)}</td>
                <td className="px-5 py-3">{formatUsd(row.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
