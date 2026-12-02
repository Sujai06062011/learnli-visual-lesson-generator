"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { LessonPreview } from "@/components/LessonPreview";
import { previewUrl, topicDownloadUrl } from "@/services/api";

export default function PreviewPage() {
  const params = useParams<{ id: string; topicId: string }>();
  const src = previewUrl(params.id, params.topicId);
  return (
    <AppShell>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Link href={`/jobs/${params.id}/results`} className="text-sm text-[#1d4e89]">
          Back to results
        </Link>
        <a className="rounded-lg border border-[#d0d5dd] px-3 py-2 text-sm" href={topicDownloadUrl(params.id, params.topicId)}>
          Download topic
        </a>
      </div>
      <h1 className="mb-4 text-2xl font-semibold">Lesson preview</h1>
      <p className="mb-4 text-sm text-[#607086]">
        The lesson runs inside an isolated frame. Its scripts cannot reach the generator page.
      </p>
      <LessonPreview title={params.topicId} src={src} />
    </AppShell>
  );
}
