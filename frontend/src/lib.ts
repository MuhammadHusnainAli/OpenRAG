export const cx = (...names: (string | false | null | undefined)[]) =>
  names.filter(Boolean).join(" ");

export const errorText = (e: unknown) =>
  e instanceof Error && e.message ? e.message : "Something went wrong. Try again.";

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  return kb < 1024 ? `${Math.round(kb)} KB` : `${(kb / 1024).toFixed(1)} MB`;
}

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
export const formatDate = (iso: string) => dateFormat.format(new Date(iso));
export const formatTime = (iso: string) => timeFormat.format(new Date(iso));

/** "Today", "Yesterday", "Previous 7 days" or a month, for grouping a list by age. */
export function ageGroup(iso: string, now = new Date()): string {
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const then = new Date(iso);
  const days = Math.ceil((midnight - then.getTime()) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days <= 7) return "Previous 7 days";
  return new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" }).format(then);
}
