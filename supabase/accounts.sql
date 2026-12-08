-- Team accounts and the record of who signed in, which job they started, and the tokens that job used.
-- Paste this into the Supabase SQL editor. It adds tables. It does not change boards, chapters, or topics.
-- The API uses the service role key. The browser never reads these tables.

create table if not exists public.users (
  id uuid primary key default gen_random_uuid(),
  username text not null unique,
  display_name text not null,
  password_hash text not null,
  active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.sign_ins (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references public.users(id) on delete set null,
  username text not null,
  success boolean not null,
  created_at timestamptz not null default now()
);

create table if not exists public.job_runs (
  id uuid primary key default gen_random_uuid(),
  job_id text not null,
  user_id uuid references public.users(id) on delete set null,
  username text not null default '',
  grade text not null default '',
  subject text not null default '',
  chapter_name text not null default '',
  topic_label text not null default '',
  action text not null default 'generate',
  status text not null default 'started',
  started_at timestamptz not null default now(),
  finished_at timestamptz
);

create table if not exists public.usage_calls (
  id uuid primary key default gen_random_uuid(),
  run_id uuid references public.job_runs(id) on delete cascade,
  job_id text not null,
  user_id uuid references public.users(id) on delete set null,
  username text not null default '',
  stage text not null default '',
  model text not null default '',
  input_tokens integer not null default 0,
  output_tokens integer not null default 0,
  cost_usd double precision not null default 0,
  created_at timestamptz not null default now()
);

create index if not exists sign_ins_created_at_idx on public.sign_ins (created_at desc);
create index if not exists job_runs_started_at_idx on public.job_runs (started_at desc);
create index if not exists usage_calls_run_id_idx on public.usage_calls (run_id);

alter table public.users enable row level security;
alter table public.sign_ins enable row level security;
alter table public.job_runs enable row level security;
alter table public.usage_calls enable row level security;

grant select, insert, update, delete on public.users to service_role;
grant select, insert, update, delete on public.sign_ins to service_role;
grant select, insert, update, delete on public.job_runs to service_role;
grant select, insert, update, delete on public.usage_calls to service_role;
