"use client";

import { useEffect, useState } from "react";
import { getLibrary, libraryFileUrl } from "@/services/api";
import type { LibraryChapter } from "@/types/job";

export function LibraryList({ grade, subject }: { grade: string; subject: string }) {
  const [enabled, setEnabled] = useState(false);
  const [chapters, setChapters] = useState<LibraryChapter[]>([]);

  useEffect(() => {
    let cancelled = false;
    getLibrary(grade, subject)
      .then((library) => {
        if (cancelled) return;
        setEnabled(library.enabled);
        setChapters(library.chapters);
      })
      .catch(() => {
        if (!cancelled) setEnabled(false);
      });
    return () => {
      cancelled = true;
    };
  }, [grade, subject]);

  if (!enabled) return null;

  return (
    <section className="mt-6 rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">Saved chapters</p>
      <h2 className="mt-2 text-lg font-semibold">Grade {grade} {subject}</h2>
      {chapters.length === 0 ? (
        <p className="mt-3 text-sm leading-6 text-[#607086]">
          No saved chapter for this grade and subject yet. A finished run is copied here and stays after the server restarts.
        </p>
      ) : (
        <ul className="mt-4 space-y-4">
          {chapters.map((chapter) => (
            <li key={chapter.id} className="rounded-xl border border-[#e4e8ee] p-4">
              <p className="font-medium">
                {chapter.chapter_number ? `Chapter ${chapter.chapter_number}. ` : ""}
                {chapter.title}
              </p>
              <ul className="mt-3 space-y-2">
                {chapter.topics.map((topic) => (
                  <li key={topic.topic_key} className="flex items-center justify-between gap-3 text-sm">
                    <span>{topic.title}</span>
                    {topic.zip_path ? (
                      <a className="shrink-0 rounded-lg border border-[#d0d5dd] px-3 py-1.5" href={libraryFileUrl(topic.zip_path)}>
                        Download
                      </a>
                    ) : (
                      <span className="text-[#8090a3]">Not generated</span>
                    )}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
