import {
  QueryClient, useMutation, useQuery, useQueryClient, type QueryKey,
} from "@tanstack/react-query";
import { api, ApiError } from "./client";
import type {
  Agent, ApiKey, Config, Doc, Grant, Models, PublicAgent, Session, SessionDetail, Usage, User,
  Version,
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
