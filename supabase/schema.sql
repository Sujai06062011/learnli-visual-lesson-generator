-- Paste this into the Supabase SQL editor once. The API uses the service role key.
-- The browser never reads these tables directly.

create table if not exists public.chapters (
  id uuid primary key default gen_random_uuid(),
  chapter_key text not null unique,
  grade text not null,
  subject text not null,
  chapter_number integer,
  title text not null,
  source_filename text,
  page_count integer,
  pdf_path text,
  analysis_path text,
  updated_at timestamptz not null default now()
);

create table if not exists public.topics (
  id uuid primary key default gen_random_uuid(),
  chapter_id uuid not null references public.chapters(id) on delete cascade,
  topic_key text not null,
  title text not null,
  position integer not null default 0,
  status text not null default 'pending',
  lesson_path text,
  zip_path text,
  updated_at timestamptz not null default now(),
  unique (chapter_id, topic_key)
);

alter table public.chapters enable row level security;
alter table public.topics enable row level security;

insert into storage.buckets (id, name, public)
values ('lessons', 'lessons', false)
on conflict (id) do nothing;
