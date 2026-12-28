import {
  keepPreviousData, QueryClient, useInfiniteQuery, useMutation, useQuery, useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";
import { api, ApiError } from "./client";
import type {
  Agent, ApiKey, Config, Doc, DocFilter, EvalCase, EvalRun, EvalRunDetail, Folder, Grant, LibraryPage, Models, PublicAgent, Session,
  SessionDetail, Totals, Usage, User, Version,
} from "./types";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (count, error) =>
        count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

const get = <T,>(path: string) => () => api<T>("GET", path);

/** null = signed out; an error means the server could not be asked. */
export const useMe = () =>
  useQuery({
    queryKey: ["me"],
    staleTime: 5 * 60_000,
    queryFn: () =>
      api<User>("GET", "/api/me").catch((e: unknown) => {
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return null;
        throw e;
      }),
  });
export const useConfig = () =>
  useQuery({ queryKey: ["config"], queryFn: get<Config>("/api/config"), staleTime: Infinity });
export const useModels = () =>
  useQuery({ queryKey: ["models"], queryFn: get<Models>("/api/config/models"), staleTime: Infinity });
export const useSessions = () =>
  useQuery({ queryKey: ["sessions"], queryFn: get<Session[]>("/api/sessions?limit=200") });
export const useSession = (id?: string) =>
  useQuery({
    queryKey: ["session", id],
    queryFn: get<SessionDetail>(`/api/sessions/${id}`),
    enabled: !!id,
  });

const working = (docs?: Doc[]) =>
  docs?.some((d) => d.status === "pending" || d.status === "processing") ?? false;

export const docsPath = {
  session: (id: string) => `/api/sessions/${id}/documents`,
  agent: (id: string) => `/api/agents/${id}/knowledge`,
};
export const useDocs = (listPath: string | null) =>
  useQuery({
    queryKey: ["docs", listPath],
    queryFn: get<Doc[]>(listPath ?? ""),
    enabled: listPath !== null,
    refetchInterval: (q) => (working(q.state.data) ? 2000 : false),
  });

/** Only the filters that are set, as a query string. */
export function filterQuery(filter: DocFilter, extra: Record<string, string> = {}): string {
  const params = new URLSearchParams(extra);
  for (const [key, value] of Object.entries(filter)) if (value) params.set(key, String(value));
  return params.toString();
}
/** folder: "root", a folder id, or "" for every folder. */
export const useLibrary = (filter: DocFilter, folder = "") =>
  useInfiniteQuery({
    queryKey: ["docs", "library", filter, folder],
    queryFn: ({ pageParam }) => {
      const extra: Record<string, string> = pageParam ? { cursor: pageParam } : {};
      if (folder) extra.folder = folder;
      return api<LibraryPage>("GET", `/api/library?${filterQuery(filter, extra)}`);
    },
    initialPageParam: "",
    getNextPageParam: (page) => page.next_cursor,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (working(q.state.data?.pages.flatMap((p) => p.items)) ? 4000 : false),
  });
export const useFolders = () =>
  useQuery({ queryKey: ["docs", "folders"], queryFn: get<Folder[]>("/api/library/folders") });
/** Totals per status, which is also the progress of an import. */
export const useLibrarySummary = () =>
  useQuery({
    queryKey: ["docs", "summary"],
    queryFn: get<Totals[]>("/api/library/summary"),
    refetchInterval: (q) =>
      q.state.data?.some((t) => t.group === "pending" || t.group === "processing") ? 4000 : false,
  });

export const useAgents = (kind: "mine" | "shared") =>
  useQuery({
    queryKey: ["agents", kind],
    queryFn: get<Agent[]>(kind === "mine" ? "/api/agents" : "/api/agents/shared"),
  });
export const useAgent = (id: string) =>
  useQuery({ queryKey: ["agent", id], queryFn: get<Agent>(`/api/agents/${id}`) });
export const useVersions = (id: string) =>
  useQuery({ queryKey: ["agent", id, "versions"], queryFn: get<Version[]>(`/api/agents/${id}/versions`) });
export const useGrants = (id: string) =>
  useQuery({ queryKey: ["agent", id, "access"], queryFn: get<Grant[]>(`/api/agents/${id}/access`) });
export const useEvalCases = (id: string) =>
  useQuery({ queryKey: ["agent", id, "cases"], queryFn: get<EvalCase[]>(`/api/agents/${id}/evals/cases`) });
export const useEvalRuns = (id: string) =>
  useQuery({
    queryKey: ["agent", id, "runs"],
    queryFn: get<EvalRun[]>(`/api/agents/${id}/evals/runs`),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running") ? 3000 : false),
  });
export const useEvalRun = (id: string, runId: string) =>
  useQuery({
    queryKey: ["agent", id, "runs", runId],
    queryFn: get<EvalRunDetail>(`/api/agents/${id}/evals/runs/${runId}`),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 2000 : false),
  });
export const usePublicAgent = (slug: string) =>
  useQuery({ queryKey: ["public", slug], queryFn: get<PublicAgent>(`/api/agents/public/${slug}`) });
export const useUsage = () =>
  useQuery({ queryKey: ["usage"], queryFn: get<Usage>("/api/me/usage"), staleTime: 0 });
export const useApiKeys = () =>
  useQuery({ queryKey: ["api-keys"], queryFn: get<ApiKey[]>("/api/me/api-keys") });

/** Mutation that refreshes the given queries once it succeeded. */
export function useAction<Input, Output>(
  run: (input: Input) => Promise<Output>,
  invalidate: QueryKey[] = [],
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    // Not awaited: callers' own onSuccess must run before refetched data can remount them,
    // because React Query drops those callbacks once the component is gone.
    onSuccess: () => {
      for (const queryKey of invalidate) void client.invalidateQueries({ queryKey });
    },
  });
}
