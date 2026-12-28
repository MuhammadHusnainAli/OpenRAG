import type { ReactNode } from "react";
import { errorText } from "@openrag/frontend/src/lib";
import { LoadError, Skeleton } from "@openrag/frontend/src/ui";

/** Loading, failure and data of one query, so every tab treats them the same. */
export function Loaded<T>({ query, children }: {
  query: { data?: T; error: Error | null; refetch: () => unknown }; children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return children(query.data);
  if (query.error) return <LoadError error={errorText(query.error)} retry={() => void query.refetch()} />;
  return <Skeleton lines={5} />;
}
