export type Status = "pending" | "processing" | "ready" | "failed";

export interface User {
  id: string;
  email: string;
  display_name: string | null;
  avatar_url: string | null;
  email_verified: boolean;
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
export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[] | null;
  steps: Step[] | null;
  complete: boolean;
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
  created_at: string;
  updated_at: string;
}
export interface Version {
  id: string;
  version_number: number | null;
  status: "draft" | "test" | "live" | "archived";
  system_prompt: string;
  model: string | null;
  change_summary: string | null;
  created_at: string;
  published_at: string | null;
}
export interface Grant { user_id: string; email: string; created_at: string }
export interface PublicAgent {
  name: string;
  description: string | null;
  needs_key: boolean;
  is_live: boolean;
}
export interface Usage {
  tokens_used: number;
  tokens_limit: number;
  tokens_remaining: number;
  resets_at: string;
}
export interface ApiKey {
  id: string;
  name: string;
  key_prefix: string;
  last_used_at: string | null;
  expires_at: string | null;
  created_at: string;
}
