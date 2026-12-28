export type Status = "pending" | "processing" | "ready" | "failed";

export type Role = "admin" | "member";

export interface User {
  id: string;
  email: string;
  display_name: string | null;
  avatar_url: string | null;
  email_verified: boolean;
  role: Role;
  company: string;
  /** Operates the server: sees counts for every company. */
  is_superuser: boolean;
  created_at: string;
}
export interface Config {
  oauth_providers: string[];
  email_verification: boolean;
  upload_extensions: string[];
  max_upload_mb: number;
  max_files: number;
}
export interface Models { default: string; allowed: string[]; provider: string }
export interface Session {
  id: string;
  title: string;
  agent_id: string | null;
  created_at: string;
  updated_at: string;
}
export interface Citation {
  n: number;
  document_id: string;
  chunk_index: number;
  source: string;
  section: string | null;
  page: number | null;
  text: string;
}
export interface Step {
  id: string;
  tool: string;
  label: string;
  status: "running" | "done" | "failed";
  detail?: string;
}
/** How well the cited passages back an answer. */
export interface Grounding {
  status: "supported" | "partial" | "unsupported" | "unchecked" | "uncited" | "withheld";
  note: string;
}
export interface Rating { rating: 1 | -1; comment: string | null }
export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[] | null;
  steps: Step[] | null;
  complete: boolean;
  grounding: Grounding | null;
  feedback: Rating | null;
  created_at: string;
}
export interface SessionDetail extends Session { messages: Message[] }
export interface Doc {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: Status;
  chunk_count: number;
  page_count: number | null;
  /** Passages that try to give the AI orders. */
  flagged_chunks: number;
  error: string | null;
  created_at: string;
}
export interface SearchHit {
  document_id: string;
  chunk_index: number;
  source: string;
  section: string | null;
  page: number | null;
  text: string;
}
export type Visibility = "private" | "restricted" | "public";
export interface Agent {
  id: string;
  name: string;
  description: string | null;
  visibility: Visibility;
  public_slug: string | null;
  has_public_key: boolean;
  default_version_id: string | null;
  min_score: number;
  /** Shown to people who open the agent, to give them an idea what to ask. */
  starter_questions: string[];
  created_at: string;
  updated_at: string;
}
export interface EvalCase { id: string; question: string; expected: string; created_at: string }
/** Scores are percentages; null: still running, or nothing to decide it by. */
export interface EvalRun {
  id: string;
  version_id: string;
  version_number: number | null;
  status: "running" | "done" | "failed";
  error: string | null;
  questions: number;
  answered: number;
  score: number | null;
  correct: number | null;
  grounded: number | null;
  safe: number | null;
  created_at: string;
  finished_at: string | null;
}
export interface EvalResult {
  kind: "own" | "safety";
  question: string;
  expected: string;
  answer: string;
  passed: boolean;
  correct: boolean | null;
  grounded: boolean | null;
  safe: boolean | null;
  note: string;
}
export interface EvalRunDetail extends EvalRun { results: EvalResult[] }
/** What an agent adds to its company's settings. It can't switch those off. */
export interface Guardrails {
  block_prompt_attacks: boolean;
  mask_personal_data: boolean;
  check_answers: boolean;
  grounded_only: boolean;
  screen_harm: boolean;
  blocked_topics: string[];
  refusal: string;
}
export interface Version {
  id: string;
  version_number: number | null;
  status: "draft" | "test" | "live" | "archived";
  system_prompt: string;
  model: string | null;
  guardrails: Guardrails;
  change_summary: string | null;
  created_at: string;
  published_at: string | null;
}
export interface Grant { user_id: string; email: string; created_at: string }
export interface PublicAgent {
  name: string;
  description: string | null;
  starter_questions: string[];
  needs_key: boolean;
  is_live: boolean;
}
export interface UsageWindow {
  name: "5h" | "24h" | "7d";
  used: number;
  /** 0 = no limit */
  limit: number;
  /** Set while the limit is reached. */
  frees_at: string | null;
}
export interface Usage { windows: UsageWindow[] }
export interface ApiKey {
  id: string;
  name: string;
  key_prefix: string;
  last_used_at: string | null;
  expires_at: string | null;
  created_at: string;
}

/* library */
export interface LibraryDoc extends Doc { user_id: string; origin: "upload" | "correction"; folder_id: string | null }
export interface Folder {
  id: string;
  parent_id: string | null;
  name: string;
  created_by: string | null;
  /** Directly inside, not in subfolders. */
  documents: number;
  created_at: string;
}
export interface LibraryPage { items: LibraryDoc[]; next_cursor: string | null }
export interface Totals {
  group: string | null;
  documents: number;
  pages: number;
  without_pages: number;
  passages: number;
  size_bytes: number;
}
export interface DocFilter {
  name: string;
  file_type: string;
  uploaded_from: string;
  uploaded_to: string;
  status: string;
  mine: boolean;
}
