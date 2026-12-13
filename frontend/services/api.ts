import type { Health, Job, LibraryChapter, Summary } from "@/types/job";

async function parse<T>(response: Response): Promise<T> {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : `The request failed (${response.status}).`;
    throw new Error(detail);
  }
  return data as T;
}

export function getHealth() {
  return fetch("/api/health", { cache: "no-store" }).then((response) => parse<Health>(response));
}

export function getLibrary(grade: string, subject: string) {
  const query = new URLSearchParams({ grade, subject });
  return fetch(`/api/library?${query}`, { cache: "no-store" }).then((response) =>
    parse<{ enabled: boolean; chapters: LibraryChapter[] }>(response),
  );
}

export function libraryFileUrl(path: string) {
  return `/api/library/file?path=${encodeURIComponent(path)}`;
}

export function generateLibraryTopic(chapterId: string, topicKey: string, rerun: boolean, strictLayout = true) {
  return fetch(`/api/library/chapters/${chapterId}/generate`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ topic_keys: [topicKey], rerun, strict_layout: strictLayout }),
  }).then((response) => parse<Job>(response));
}

const PDF_CHUNK = 3 * 1024 * 1024;

export async function createJob(file: File, fields: { grade: string; subject: string; strictLayout: boolean }) {
  const opened = await fetch("/api/jobs/uploads", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      filename: file.name,
      size: file.size,
      grade: fields.grade,
      subject: fields.subject,
      strict_layout: fields.strictLayout ? "1" : "0",
    }),
  }).then((response) => parse<{ upload_id: string }>(response));
  for (let offset = 0, index = 0; offset < file.size; offset += PDF_CHUNK, index += 1) {
    const chunk = file.slice(offset, Math.min(offset + PDF_CHUNK, file.size));
    await fetch(`/api/jobs/uploads/${opened.upload_id}/chunks?index=${index}`, {
      method: "POST",
      headers: { "content-type": "application/octet-stream" },
      body: chunk,
    }).then((response) => parse<{ received: number }>(response));
  }
  return fetch(`/api/jobs/uploads/${opened.upload_id}/finish`, { method: "POST" }).then((response) => parse<Job>(response));
}

export function updateChapter(jobId: string, chapterName: string) {
  return fetch(`/api/jobs/${jobId}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ chapter_name: chapterName }),
  }).then((response) => parse<Job>(response));
}

export function startJob(jobId: string) {
  return fetch(`/api/jobs/${jobId}/start`, { method: "POST" }).then((response) => parse<Job>(response));
}

export function generateTopics(jobId: string, topicIds: string[]) {
  return fetch(`/api/jobs/${jobId}/generate`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ topic_ids: topicIds }),
  }).then((response) => parse<Job>(response));
}

export function getJob(jobId: string) {
  return fetch(`/api/jobs/${jobId}`, { cache: "no-store" }).then((response) => parse<Job>(response));
}

export function getSummary(jobId: string) {
  return fetch(`/api/jobs/${jobId}/summary`, { cache: "no-store" }).then((response) => parse<Summary>(response));
}

export function retryJob(jobId: string) {
  return fetch(`/api/jobs/${jobId}/retry`, { method: "POST" }).then((response) => parse<Job>(response));
}

export function cancelJob(jobId: string) {
  return fetch(`/api/jobs/${jobId}/cancel`, { method: "POST" }).then((response) => parse<Job>(response));
}

export function topicDownloadUrl(jobId: string, topicId: string) {
  return `/api/jobs/${jobId}/topics/${topicId}/download`;
}

export function chapterDownloadUrl(jobId: string) {
  return `/api/jobs/${jobId}/download`;
}

export function previewUrl(jobId: string, topicId: string) {
  return `/api/jobs/${jobId}/preview/${topicId}`;
}
