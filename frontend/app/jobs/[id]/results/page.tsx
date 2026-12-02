"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ResultsSummary } from "@/components/ResultsSummary";
import { getSummary } from "@/services/api";
import type { Summary } from "@/types/job";

export default function ResultsPage() {
  const params = useParams<{ id: string }>();
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getSummary(params.id)
      .then(setSummary)
      .catch((reason) => setError(reason instanceof Error ? reason.message : "Results are not ready."));
  }, [params.id]);

  return (
    <AppShell>
      <Link href={`/jobs/${params.id}`} className="text-sm text-[#1d4e89]">
        Back to progress
      </Link>
      <h1 className="mt-3 text-2xl font-semibold">Generation results</h1>
      {error ? <p className="mt-4 text-sm text-[#b42318]">{error}</p> : null}
      {!summary && !error ? <p className="mt-4 text-sm text-[#607086]">Loading the chapter summary…</p> : null}
      {summary ? (
        <div className="mt-6">
          <ResultsSummary jobId={params.id} summary={summary} />
        </div>
      ) : null}
    </AppShell>
  );
}
