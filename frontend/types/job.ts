export type StageStatus =
  | "pending"
  | "in_progress"
  | "completed"
  | "failed"
  | "needs_revision"
  | "skipped";

export type Stage = {
  id: string;
  name: string;
  status: StageStatus;
  detail: string;
  error: string;
  skip_reason: string;
};

export type TopicStage = { stage_id: string; status: StageStatus; detail: string };

export type TopicProgress = {
  id: string;
  title: string;
  status: StageStatus;
  detail: string;
  review_status: string;
  qa_status: string;
  stages: TopicStage[];
};

export type JobEvent = {
  id: number;
  level: string;
  message: string;
  stage_id: string | null;
  topic_id: string | null;
  created_at: string;
};

export type Job = {
  job_id: string;
  grade: string;
  subject: string;
  chapter_name: string;
  detected_chapter_name: string;
  chapter_number: number | null;
  filename: string;
  size_bytes: number;
  page_count: number;
  status: string;
  percentage: number;
  current_stage: string;
  current_stage_name: string;
  current_topic: string | null;
  started_at: string | null;
  created_at: string;
  finished_at: string | null;
  eta_seconds: number | null;
  generation_mode: string;
  download_ready: boolean;
  warnings: { message: string; severity: string }[];
  error: string | null;
  stages: Stage[];
  topics: TopicProgress[];
  events: JobEvent[];
  usage?: Usage | null;
};

export type UsageLine = {
  title: string;
  input_tokens: number;
  output_tokens: number;
  duration_seconds: number;
  elapsed_seconds: number;
  cost_usd: number | null;
};

export type Usage = {
  input_tokens: number;
  output_tokens: number;
  duration_seconds: number;
  elapsed_seconds: number;
  cost_usd: number | null;
  topics: UsageLine[];
};

export type Summary = {
  chapter_title: string;
  grade: string;
  subject: string;
  objectives: string[];
  topic_count: number;
  lesson_count: number;
  review: { approved: number; human_review: number; needs_revision: number };
  qa: { passed: number; failed: number };
  warnings: string[];
  topics: { id: string; title: string; pages: number[]; review_status: string; qa_status: string }[];
  download_ready: boolean;
  usage?: Usage | null;
};

export type Health = {
  status: string;
  generation_mode: string;
  active_job_id: string | null;
  retention_hours: number;
  archive_enabled?: boolean;
};

export type LibraryTopic = {
  topic_key: string;
  title: string;
  position: number;
  status: string;
  zip_path: string | null;
};

export type LibraryChapter = {
  id: string;
  title: string;
  chapter_number: number | null;
  page_count: number | null;
  analysis_path?: string | null;
  topics: LibraryTopic[];
};
