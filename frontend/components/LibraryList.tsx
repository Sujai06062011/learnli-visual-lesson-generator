"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { generateLibraryTopic, getLibrary, libraryFileUrl } from "@/services/api";
import type { LibraryChapter } from "@/types/job";

export function LibraryList({
  grade,
  subject,
  strictLayout = true,
  onStatus,
}: {
  grade: string;
  subject: string;
  strictLayout?: boolean;
  onStatus?: (status: { loading: boolean; chapters: LibraryChapter[] }) => void;
}) {
  const router = useRouter();
  const [enabled, setEnabled] = useState(false);
  const [chapters, setChapters] = useState<LibraryChapter[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchedFor, setFetchedFor] = useState("");
  const [busyKey, setBusyKey] = useState("");
  const [error, setError] = useState("");
  const requestKey = `${grade}\0${subject}`;
  const onStatusRef = useRef(onStatus);
  onStatusRef.current = onStatus;

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setChapters([]);
    onStatusRef.current?.({ loading: true, chapters: [] });
    getLibrary(grade, subject)
      .then((library) => {
        if (cancelled) return;
        const next = library.enabled ? library.chapters : [];
        setEnabled(library.enabled);
        setChapters(next);
        setFetchedFor(`${grade}\0${subject}`);
        setLoading(false);
        onStatusRef.current?.({ loading: false, chapters: next });
      })
      .catch(() => {
        if (cancelled) return;
        setEnabled(false);
        setChapters([]);
        setFetchedFor(`${grade}\0${subject}`);
        setLoading(false);
        onStatusRef.current?.({ loading: false, chapters: [] });
      });
    return () => {
      cancelled = true;
    };
  }, [grade, subject]);

  async function run(chapter: LibraryChapter, topicKey: string, rerun: boolean) {
    setBusyKey(topicKey);
    setError("");
    try {
      const job = await generateLibraryTopic(chapter.id, topicKey, rerun, strictLayout);
      router.push(`/jobs/${job.job_id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The topic could not be started.");
      setBusyKey("");
    }
  }

  if (loading || fetchedFor !== requestKey || !enabled || chapters.length === 0) return null;

  return (
    <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">Saved chapters</p>
      <h2 className="mt-2 text-lg font-semibold">Grade {grade} {subject}</h2>
      <p className="mt-2 text-sm leading-6 text-[#607086]">
        Generate continues a topic from the last saved step. Re-run starts that topic over. The PDF is not read again.
      </p>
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
                      <span className="flex shrink-0 gap-2">
                        <a className="rounded-lg border border-[#d0d5dd] px-3 py-1.5" href={libraryFileUrl(topic.zip_path)}>
                          Download
                        </a>
                        <button
                          type="button"
                          disabled={busyKey !== ""}
                          onClick={() => void run(chapter, topic.topic_key, true)}
                          className="rounded-lg border border-[#d0d5dd] px-3 py-1.5 disabled:opacity-40"
                        >
                          {busyKey === topic.topic_key ? "Starting…" : "Re-run"}
                        </button>
                      </span>
                    ) : chapter.analysis_path ? (
                      <button
                        type="button"
                        disabled={busyKey !== ""}
                        onClick={() => void run(chapter, topic.topic_key, false)}
                        className="shrink-0 rounded-lg bg-[#123044] px-3 py-1.5 font-medium text-white disabled:opacity-40"
                      >
                        {busyKey === topic.topic_key ? "Starting…" : "Generate"}
                      </button>
                    ) : (
                      <span className="text-[#8090a3]">Add the PDF once</span>
                    )}
                  </li>
                ))}
              </ul>
            </li>
          ))}
      </ul>
      {error ? <p className="mt-4 text-sm text-[#b42318]">{error}</p> : null}
    </section>
  );
}
