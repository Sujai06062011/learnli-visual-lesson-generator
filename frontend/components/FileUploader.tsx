"use client";

import { FileText, Upload, X } from "lucide-react";
import { useRef, useState } from "react";
import { formatBytes } from "@/lib/format";

export function FileUploader({
  file,
  onFile,
  error,
}: {
  file: File | null;
  onFile: (file: File | null) => void;
  error?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [active, setActive] = useState(false);

  function take(next: File | null) {
    if (next && !next.name.toLowerCase().endsWith(".pdf")) {
      onFile(null);
      return;
    }
    onFile(next);
  }

  return (
    <div>
      <label
        onDragOver={(event) => {
          event.preventDefault();
          setActive(true);
        }}
        onDragLeave={() => setActive(false)}
        onDrop={(event) => {
          event.preventDefault();
          setActive(false);
          take(event.dataTransfer.files?.[0] ?? null);
        }}
        className={`flex w-full cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed px-6 py-10 text-center transition ${
          active ? "border-[#1d4e89] bg-[#f3f7fb]" : "border-[#cfd6e0] bg-[#fbfcfd]"
        }`}
      >
        <Upload className="mb-3 h-6 w-6 text-[#1d4e89]" />
        <span className="font-medium">Drop a chapter PDF here</span>
        <span className="mt-1 text-sm text-[#607086]">or browse files. PDF only.</span>
        <input
          ref={input}
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          onChange={(event) => {
            take(event.target.files?.[0] ?? null);
            event.target.value = "";
          }}
        />
      </label>
      {file ? (
        <div className="mt-3 flex items-center justify-between rounded-xl border border-[#e4e8ee] bg-white px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <FileText className="h-5 w-5 shrink-0 text-[#1d4e89]" />
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{file.name}</p>
              <p className="text-xs text-[#607086]">{formatBytes(file.size)}</p>
            </div>
          </div>
          <button type="button" aria-label="Remove file" onClick={() => onFile(null)} className="rounded-lg p-1 text-[#607086] hover:bg-[#f3f5f8]">
            <X className="h-4 w-4" />
          </button>
        </div>
      ) : null}
      {error ? <p className="mt-2 text-sm text-[#b42318]">{error}</p> : null}
    </div>
  );
}
