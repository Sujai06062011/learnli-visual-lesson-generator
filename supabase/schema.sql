-- Syllabus library.
-- A board is one syllabus: CBSE, ICSE, or a state board.
-- Each board has its own grades. Each grade has its own subjects.
-- Each subject has its own chapters, and each chapter has its own topics.
-- Paste this into the Supabase SQL editor. It replaces the first draft if that was already run.
-- The API uses the service role key. The browser never reads these tables directly.

drop table if exists public.topics;
drop table if exists public.chapters;
drop table if exists public.subjects;
drop table if exists public.grades;
drop table if exists public.boards;

create table public.boards (
  id uuid primary key default gen_random_uuid(),
  board_key text not null unique,
  name text not null,
  kind text not null check (kind in ('national', 'state', 'other')),
  created_at timestamptz not null default now()
);

create table public.grades (
  id uuid primary key default gen_random_uuid(),
  board_id uuid not null references public.boards(id) on delete cascade,
  grade_key text not null,
  label text not null,
  sort_order integer not null,
  unique (board_id, grade_key)
);

create table public.subjects (
  id uuid primary key default gen_random_uuid(),
  grade_id uuid not null references public.grades(id) on delete cascade,
  subject_key text not null,
  name text not null,
  unique (grade_id, subject_key)
);

create table public.chapters (
  id uuid primary key default gen_random_uuid(),
  subject_id uuid not null references public.subjects(id) on delete cascade,
  chapter_key text not null,
  chapter_number integer,
  title text not null,
  source_filename text,
  page_count integer,
  pdf_path text,
  analysis_path text,
  updated_at timestamptz not null default now(),
  unique (subject_id, chapter_key)
);

create table public.topics (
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

alter table public.boards enable row level security;
alter table public.grades enable row level security;
alter table public.subjects enable row level security;
alter table public.chapters enable row level security;
alter table public.topics enable row level security;

insert into public.boards (board_key, name, kind) values
  ('cbse', 'CBSE', 'national'),
  ('icse', 'ICSE', 'national')
on conflict (board_key) do nothing;

-- Another state board is one more row, for example:
-- insert into public.boards (board_key, name, kind)
-- values ('wb-wbbse', 'West Bengal Board of Secondary Education', 'state');

insert into public.grades (board_id, grade_key, label, sort_order)
select boards.id, grades.grade_key, grades.label, grades.sort_order
from public.boards
cross join (
  values
    ('kg', 'KG', 0),
    ('1', 'Class 1', 1),
    ('2', 'Class 2', 2),
    ('3', 'Class 3', 3),
    ('4', 'Class 4', 4),
    ('5', 'Class 5', 5),
    ('6', 'Class 6', 6),
    ('7', 'Class 7', 7),
    ('8', 'Class 8', 8),
    ('9', 'Class 9', 9),
    ('10', 'Class 10', 10),
    ('11', 'Class 11', 11),
    ('12', 'Class 12', 12)
) as grades(grade_key, label, sort_order)
on conflict (board_id, grade_key) do nothing;

insert into storage.buckets (id, name, public)
values ('lessons', 'lessons', false)
on conflict (id) do nothing;
