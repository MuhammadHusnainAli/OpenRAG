import type { Rating, Role, Totals, UsageWindow } from "@openrag/frontend/src/api/types";

export interface Overview {
  company: string;
  library: Totals;
  chats: Totals;
  agents: Totals;
  by_type: Totals[];
  by_month: Totals[];
  by_status: Totals[];
  members: number;
  questions_30d: number;
  helpful_30d: number;
  not_helpful_30d: number;
  guardrails_30d: number;
}
export interface Member {
  id: string;
  email: string;
  display_name: string | null;
  role: Role;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}
export interface Invite { id: string; email: string; role: Role; expires_at: string }
export interface CompanySettings {
  name: string;
  block_prompt_attacks: boolean;
  mask_personal_data: boolean;
  check_answers: boolean;
  grounded_only: boolean;
  screen_harm: boolean;
}
export interface FeedbackItem extends Rating {
  id: string;
  user: string;
  question: string | null;
  answer: string;
  from_agent: boolean;
  correction_id: string | null;
  created_at: string;
}
export interface GuardrailEvent {
  id: string;
  kind: string;
  detail: string;
  user: string | null;
  created_at: string;
}
export interface Company {
  id: string;
  name: string;
  created_at: string;
  members: number;
  documents: number;
  pages: number;
  chunks: number;
  bytes: number;
  waiting: number;
  failed: number;
  /** Tokens per person. null = the server's setting, 0 = no limit. */
  limit_5h: number | null;
  limit_24h: number | null;
  limit_7d: number | null;
}
export type WindowName = UsageWindow["name"];
export interface Portal { app_url: string; default_limits: Record<WindowName, number> }
export interface MemberUsage { id: string; email: string; used_5h: number; used_24h: number; used_7d: number }
export interface UsageReport { limits: Record<WindowName, number>; members: MemberUsage[] }
/** An agent and its latest evaluation, in percent. */
export interface AgentQuality {
  id: string;
  name: string;
  owner: string;
  visibility: string;
  live_version: number | null;
  min_score: number;
  tested_version: number | null;
  score: number | null;
  correct: number | null;
  grounded: number | null;
  safe: number | null;
  finished_at: string | null;
}
