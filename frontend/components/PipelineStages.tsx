import { AlertTriangle, Check, Circle, Loader2, Minus, X } from "lucide-react";
import { statusLabel } from "@/lib/format";
import type { Stage, StageStatus } from "@/types/job";

const tone: Record<StageStatus, string> = {
  completed: "text-[#0f7a45]",
  in_progress: "text-[#1d4e89]",
  pending: "text-[#98a2b3]",
  failed: "text-[#b42318]",
  needs_revision: "text-[#b54708]",
  skipped: "text-[#667085]",
};

function Icon({ status }: { status: StageStatus }) {
  if (status === "completed") return <Check className="h-4 w-4" />;
  if (status === "in_progress") return <Loader2 className="h-4 w-4 animate-spin" />;
  if (status === "failed") return <X className="h-4 w-4" />;
  if (status === "needs_revision") return <AlertTriangle className="h-4 w-4" />;
  if (status === "skipped") return <Minus className="h-4 w-4" />;
  return <Circle className="h-4 w-4" />;
}

export function PipelineStages({ stages }: { stages: Stage[] }) {
  return (
    <section className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
      <h2 className="text-sm font-semibold uppercase tracking-[0.14em] text-[#607086]">Pipeline</h2>
      <ol className="mt-4 space-y-3">
        {stages.map((stage) => (
          <li key={stage.id} className="flex gap-3">
            <span className={`mt-0.5 ${tone[stage.status]}`}>
              <Icon status={stage.status} />
            </span>
            <div className="min-w-0">
              <p className="text-sm font-medium">
                {stage.name} <span className={`font-normal capitalize ${tone[stage.status]}`}>— {statusLabel(stage.status)}</span>
              </p>
              {stage.detail ? <p className="text-sm text-[#607086]">{stage.detail}</p> : null}
              {stage.error ? <p className="text-sm text-[#b42318]">{stage.error}</p> : null}
              {stage.skip_reason ? <p className="text-sm text-[#667085]">{stage.skip_reason}</p> : null}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
