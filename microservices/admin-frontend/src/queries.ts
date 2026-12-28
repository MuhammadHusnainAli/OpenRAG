import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@openrag/frontend/src/api/client";
import { filterQuery } from "@openrag/frontend/src/api/queries";
import type { DocFilter, Totals } from "@openrag/frontend/src/api/types";
import type {
  AgentQuality, Company, CompanySettings, FeedbackItem, GuardrailEvent, Invite, Member, Overview, Portal, UsageReport,
} from "./types";

const useAdmin = <T,>(path: string) =>
  useQuery({
    queryKey: ["admin", ...path.split("?")],
    queryFn: () => api<T>("GET", `/api/admin/${path}`),
    placeholderData: keepPreviousData,
  });
export const useOverview = () => useAdmin<Overview>("overview");
export const useDocStats = (filter: DocFilter, groupBy: string) =>
  useAdmin<Totals[]>(`documents/stats?${filterQuery(filter, groupBy ? { group_by: groupBy } : {})}`);
export const useMembers = () => useAdmin<Member[]>("members");
export const useInvites = () => useAdmin<Invite[]>("invites");
export const useCompanySettings = () => useAdmin<CompanySettings>("settings");
export const useFeedback = (query: string) => useAdmin<FeedbackItem[]>(`feedback?${query}`);
export const useGuardrails = (limit: number) => useAdmin<GuardrailEvent[]>(`guardrails?limit=${limit}`);
export const useCompanies = () => useAdmin<Company[]>("companies");
export const useUsageReport = () => useAdmin<UsageReport>("usage");
export const useAgentQuality = () => useAdmin<AgentQuality[]>("agents");
export const usePortal = () => useAdmin<Portal>("portal");
