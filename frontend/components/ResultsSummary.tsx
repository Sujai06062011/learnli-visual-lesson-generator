"use client";

import Link from "next/link";
import { UsagePanel } from "@/components/UsagePanel";
import { chapterDownloadUrl, topicDownloadUrl } from "@/services/api";
import type { Summary } from "@/types/job";

export function ResultsSummary({ jobId, summary }: { jobId: string; summary: Summary }) {
  return (
    <div className="space-y-6">
      <section className="grid gap-3 sm:grid-cols-4">
        {[
          ["Topics", String(summary.topic_count)],
          ["Lessons", String(summary.lesson_count)],
          ["Reviews approved", String(summary.review.approved)],
          ["QA passed", String(summary.qa.passed)],
        ].map(([label, value]) => (
          <div key={label} className="rounded-2xl border border-[#e4e8ee] bg-white p-4 shadow-sm">
            <p className="text-xs uppercase tracking-[0.14em] text-[#607086]">{label}</p>
            <p className="mt-2 text-2xl font-semibold">{value}</p>
          </div>
        ))}
      </section>
      {summary.review.human_review > 0 ? (
        <p className="rounded-xl border border-[#f5d7a1] bg-[#fff8eb] px-4 py-3 text-sm text-[#8a4b08]">
          {summary.review.human_review} topic{summary.review.human_review === 1 ? "" : "s"} need a human scientific check before classroom use.
        </p>
      ) : null}
      <UsagePanel usage={summary.usage} />
      <section className="overflow-hidden rounded-2xl border border-[#e4e8ee] bg-white shadow-sm">
        <div className="flex items-center justify-between border-b border-[#eef1f4] px-5 py-4">
          <h2 className="font-semibold">{summary.chapter_title}</h2>
          {summary.download_ready ? (
            <a className="rounded-lg bg-[#123044] px-3 py-2 text-sm font-medium text-white" href={chapterDownloadUrl(jobId)}>
              Download chapter
            </a>
          ) : null}
        </div>
        <ul className="divide-y divide-[#eef1f4]">
          {summary.topics.map((topic) => (
            <li key={topic.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="font-medium">{topic.title}</p>
                <p className="text-sm text-[#607086]">
                  Review {topic.review_status || "pending"} · QA {topic.qa_status || "pending"}
                  {topic.pages?.length ? ` · pp. ${topic.pages[0]}–${topic.pages[topic.pages.length - 1]}` : ""}
                </p>
              </div>
              <div className="flex gap-2">
                <Link className="rounded-lg border border-[#d0d5dd] px-3 py-2 text-sm" href={`/jobs/${jobId}/preview/${topic.id}`}>
                  Preview
                </Link>
                <a className="rounded-lg border border-[#d0d5dd] px-3 py-2 text-sm" href={topicDownloadUrl(jobId, topic.id)}>
                  Download topic
                </a>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
