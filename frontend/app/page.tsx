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
  const [grade, setGrade] = useState("");
  const [subject, setSubject] = useState("");
  const [lookup, setLookup] = useState<{ grade: string; subject: string } | null>(null);
  const [strictLayout, setStrictLayout] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [draft, setDraft] = useState<Job | null>(null);
  const [chapter, setChapter] = useState("");
  const [health, setHealth] = useState<Health | null>(null);
  const [saved, setSaved] = useState<LibraryChapter[]>([]);
  const [libraryLoading, setLibraryLoading] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null));
  }, []);

  function loadChapters() {
    if (!grade || !subject) return;
    setLibraryLoading(true);
    setSaved([]);
    setFile(null);
    setDraft(null);
    setChapter("");
    setError("");
    setAddOpen(false);
    setLookup({ grade, subject });
  }

  async function inspect(next: File | null, nextGrade = lookup?.grade || grade, nextSubject = lookup?.subject || subject, nextStrict = strictLayout) {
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
      const job = await createJob(next, { grade: nextGrade, subject: nextSubject, strictLayout: nextStrict });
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

  function UploadForm() {
    return (
      <div className="mt-5">
        <div className="mt-5">
          <FileUploader file={file} onFile={(next) => void inspect(next)} error={error} />
        </div>
        {busy && !draft ? <p className="mt-4 text-sm text-[#1d4e89]">Uploading the chapter…</p> : null}
        {draft ? (
          <label className="mt-5 block">
            <span className="text-sm font-medium">Detected chapter</span>
            <input
              value={chapter}
              onChange={(event) => setChapter(event.target.value)}
              className="mt-2 w-full rounded-xl border border-[#d0d5dd] px-3 py-2 text-sm outline-none focus:border-[#1d4e89]"
            />
            <span className="mt-1 block text-xs text-[#607086]">
              {draft.page_count} pages.
              {chapter.trim() ? "" : " The chapter name was not on the opening pages. Type it here."}
            </span>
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
    );
  }

  return (
    <AppShell>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">Visual lessons</p>
            <h1 className="mt-2 text-2xl font-semibold">Choose a grade, then a chapter</h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-[#607086]">
              Pick a grade and a subject, then Go. A chapter that was already read lists its topics. The PDF is read only the first time a chapter is added.
            </p>
            <div className="mt-6 grid gap-5 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] sm:items-end">
              <SelectField label="Grade" value={grade} placeholder="Select grade" options={["6", "7", "8", "9", "10", "11", "12"]} render={(value) => `Grade ${value}`} onChange={setGrade} />
              <SelectField label="Subject" value={subject} placeholder="Select subject" options={["Physics", "Chemistry", "Biology", "Science", "Maths"]} render={(value) => value} onChange={setSubject} />
              <button
                type="button"
                disabled={!grade || !subject}
                onClick={loadChapters}
                className="rounded-xl bg-[#123044] px-5 py-2 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-40"
              >
                Go
              </button>
            </div>
            <label className="mt-5 flex items-start gap-3 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={strictLayout}
                onChange={(event) => {
                  const next = event.target.checked;
                  setStrictLayout(next);
                  if (file && lookup) void inspect(file, lookup.grade, lookup.subject, next);
                }}
              />
              <span>
                <span className="font-medium">Three sections, three steps each</span>
                <span className="mt-1 block text-[#607086]">On for Physics and Chemistry. Turn it off for a biology lesson that follows the headings in the topic, with at most 20 pictures.</span>
              </span>
            </label>
          </section>
          {lookup ? (
            <LibraryList
              grade={lookup.grade}
              subject={lookup.subject}
              strictLayout={strictLayout}
              onStatus={(status) => {
                setLibraryLoading(status.loading);
                if (!status.loading) setSaved(status.chapters);
              }}
            />
          ) : null}
          {lookup && libraryLoading ? (
            <section className="flex min-h-72 items-center justify-center rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm" aria-live="polite" aria-busy="true">
              <div className="flex items-center gap-3 text-sm text-[#607086]">
                <span className="h-5 w-5 animate-spin rounded-full border-2 border-[#d0d5dd] border-t-[#123044]" />
                Loading chapters…
              </div>
            </section>
          ) : lookup && saved.length > 0 ? (
            <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
              <button
                type="button"
                className="flex w-full items-center justify-between text-left"
                aria-expanded={addOpen}
                onClick={() => setAddOpen((open) => !open)}
              >
                <span>
                  <span className="block text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">Another chapter</span>
                  <span className="mt-1 block text-lg font-semibold">Upload a chapter that is not listed</span>
                </span>
                <span className="text-sm text-[#607086]">{addOpen ? "Hide" : "Show"}</span>
              </button>
              {addOpen ? <UploadForm /> : null}
            </section>
          ) : lookup ? (
            <section className="rounded-2xl border border-[#e4e8ee] bg-white p-6 shadow-sm">
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#607086]">No saved chapters</p>
              <h2 className="mt-2 text-lg font-semibold">Upload the chapter PDF</h2>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-[#607086]">
                Grade {lookup?.grade} {lookup?.subject} has no saved chapter yet. The PDF is read once, then the topics stay here.
              </p>
              <UploadForm />
            </section>
          ) : null}
        </div>
        <aside className="space-y-4">
          <div className="rounded-2xl border border-[#e4e8ee] bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold">How a topic runs</h2>
            <p className="mt-2 text-sm leading-6 text-[#607086]">
              Generate continues a topic from the last saved step. Download opens a finished lesson. Re-run is the only fresh start. One generation runs at a time.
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
              ? "Each finished step of a topic is kept with the chapter. Generate continues from the last one."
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

function SelectField({
  label,
  value,
  placeholder,
  options,
  render,
  onChange,
}: {
  label: string;
  value: string;
  placeholder: string;
  options: string[];
  render: (value: string) => string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="text-sm font-medium">{label}</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="mt-2 w-full rounded-xl border border-[#d0d5dd] bg-white px-3 py-2 text-sm outline-none focus:border-[#1d4e89]"
      >
        <option value="">{placeholder}</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {render(option)}
          </option>
        ))}
      </select>
    </label>
  );
}
