"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { FileUploader } from "@/components/FileUploader";
import { LibraryList } from "@/components/LibraryList";
import { createJob, getHealth, startJob, updateChapter } from "@/services/api";
import type { Health, Job, LibraryChapter } from "@/types/job";

export default function HomePage() {
  const router = useRouter();
  const [grade, setGrade] = useState("12");
  const [subject, setSubject] = useState("Chemistry");
  const [file, setFile] = useState<File | null>(null);
  const [draft, setDraft] = useState<Job | null>(null);
  const [chapter, setChapter] = useState("");
  const [health, setHealth] = useState<Health | null>(null);
  const [saved, setSaved] = useState<LibraryChapter[]>([]);
  const [addOpen, setAddOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  async function inspect(next: File | null, nextGrade = grade, nextSubject = subject) {
    setFile(next);
    setDraft(null);
    setChapter("");
    setError("");
    if (!next) return;
    if (!next.name.toLowerCase().endsWith(".pdf")) {
      setError("Upload a PDF chapter.");
      return;
    }
    setBusy(true);
    try {
      const form = new FormData();
      form.set("grade", nextGrade);
      form.set("subject", nextSubject);
      form.set("file", next);
      const job = await createJob(form);
      setDraft(job);
      setChapter(job.detected_chapter_name || job.chapter_name || "");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The PDF could not be read.");
    } finally {
      setBusy(false);
    }
  }

  async function generate() {
    if (!draft) return;
    setBusy(true);
    setError("");
    try {
      if (chapter.trim() && chapter.trim() !== draft.chapter_name) {
        await updateChapter(draft.job_id, chapter.trim());
      }
      await startJob(draft.job_id);
      router.push(`/jobs/${draft.job_id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Generation could not start.");
      setBusy(false);
    }
  }

  const alreadySaved = draft ? saved.find((item) => sameChapter(item, chapter || draft.chapter_name, draft.chapter_number)) : undefined;

  return (
    <AppShell>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">Visual lessons</p>
            <h1 className="mt-2 text-2xl font-semibold">Choose a grade, then a chapter</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-[#607086]">
              A chapter that was already read lists its topics here. Generate a topic that has not been built, or download and re-run one that has. The PDF is read only the first time a chapter is added.
            </p>
            <div className="mt-6 grid gap-5 sm:grid-cols-2">
              <Choice label="Grade" value={grade} options={["11", "12"]} render={(value) => `Grade ${value}`} onChange={(value) => { setGrade(value); if (file) void inspect(file, value, subject); }} />
              <Choice label="Subject" value={subject} options={["Physics", "Chemistry"]} render={(value) => value} onChange={(value) => { setSubject(value); if (file) void inspect(file, grade, value); }} />
            </div>
          </section>
          <LibraryList
            grade={grade}
            subject={subject}
            onChapters={(chapters) => {
              setSaved(chapters);
              setAddOpen(chapters.length === 0);
            }}
          />
          <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
            <button
              type="button"
              className="flex w-full items-center justify-between text-left"
              aria-expanded={addOpen}
              onClick={() => setAddOpen((open) => !open)}
            >
              <span>
                <span className="block text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">First time only</span>
                <span className="mt-1 block text-lg font-semibold">Add a chapter that is not listed</span>
              </span>
              <span className="text-sm text-[#607086]">{addOpen ? "Hide" : "Show"}</span>
            </button>
            {addOpen ? (
              <div className="mt-5">
                <p className="max-w-2xl text-sm leading-6 text-[#607086]">
                  Upload the chapter PDF once. That reads the pages and saves the topic list. Later visits use the list above.
                </p>
                <div className="mt-5">
                  <FileUploader file={file} onFile={(next) => void inspect(next)} error={error} />
                </div>
                {busy && !draft ? <p className="mt-4 text-sm text-[#1d4e89]">Reading the chapter title…</p> : null}
                {draft ? (
                  <label className="mt-5 block">
                    <span className="text-sm font-medium">Detected chapter</span>
                    <input
                      value={chapter}
                      onChange={(event) => setChapter(event.target.value)}
                      className="mt-2 w-full rounded-xl border border-[#d0d5dd] px-3 py-2 text-sm outline-none focus:border-[#1d4e89]"
                    />
                    <span className="mt-1 block text-xs text-[#607086]">{draft.page_count} pages.</span>
                  </label>
                ) : null}
                {alreadySaved?.analysis_path ? (
                  <p className="mt-4 rounded-xl bg-[#f4f8fc] px-4 py-3 text-sm leading-6 text-[#1d4e89]">
                    {alreadySaved.title} is already saved. Choose a topic in the list. This PDF will not be read again.
                  </p>
                ) : (
                  <button
                    type="button"
                    disabled={!draft || !chapter.trim() || busy}
                    onClick={generate}
                    className="mt-6 rounded-xl bg-[#123044] px-5 py-2.5 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {busy && draft ? "Starting…" : "Read this chapter"}
                  </button>
                )}
              </div>
            ) : null}
          </section>
        </div>
        <aside className="space-y-4">
          <div className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold">How a topic runs</h2>
            <p className="mt-2 text-sm leading-6 text-[#607086]">
              A listed chapter keeps its topics. Generate builds one topic. Download opens a finished lesson. Re-run builds that topic again. One generation runs at a time.
            </p>
            <p className="mt-3 text-sm leading-6 text-[#607086]">
              {health?.generation_mode === "openai"
                ? "OpenAI is configured. Topics, lessons, reviews, and SVG visuals are requested from the API. Equations still have to match the extracted chapter."
                : "This server has no OpenAI key. Generation stops with an error until OPENAI_API_KEY is set. It does not draw a local substitute."}
            </p>
          </div>
          {health?.active_job_id ? (
            <a className="block rounded-2xl border border-[#d6e4f5] bg-[#f4f8fc] p-5 text-sm" href={`/jobs/${health.active_job_id}`}>
              A generation is already running. Open that job.
            </a>
          ) : null}
          <p className="text-xs leading-5 text-[#8090a3]">
            {health?.archive_enabled
              ? "A finished chapter is copied to the saved library. An unfinished job still lives only on this server’s temporary disk."
              : `Files stay on this server’s temporary disk for about ${health?.retention_hours ?? 2} hours. A restart clears an unfinished job. It is not resumed automatically.`}
          </p>
        </aside>
      </div>
    </AppShell>
  );
}

function sameChapter(saved: LibraryChapter, title: string, number: number | null) {
  const titleMatch = saved.title.trim().toLowerCase() === title.trim().toLowerCase();
  if (number && saved.chapter_number) return saved.chapter_number === number && titleMatch;
  return titleMatch;
}

function Choice({
  label,
  value,
  options,
  render,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  render: (value: string) => string;
  onChange: (value: string) => void;
}) {
  return (
    <fieldset>
      <legend className="text-sm font-medium">{label}</legend>
      <div className="mt-2 grid grid-cols-2 gap-2">
        {options.map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={value === option}
            onClick={() => onChange(option)}
            className={`rounded-xl border px-3 py-2 text-sm ${
              value === option ? "border-[#123044] bg-[#123044] text-white" : "border-[#d0d5dd] bg-white"
            }`}
          >
            {render(option)}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
