import type { WindowName } from "./types";

export const WINDOWS: [name: WindowName, label: string][] = [["5h", "5 hours"], ["24h", "24 hours"], ["7d", "7 days"]];

/** "1.5M" → 1500000, "" → null (the server's setting). undefined = not a number. */
export function parseLimit(text: string): number | null | undefined {
  const value = text.trim().replaceAll(",", "");
  if (!value) return null;
  const match = /^(\d+(?:\.\d+)?)\s*([km]?)$/i.exec(value);
  if (!match) return undefined;
  const unit = { "": 1, k: 1e3, m: 1e6 }[(match[2] ?? "").toLowerCase()] ?? 1;
  return Math.round(Number(match[1]) * unit);
}

/** 1500000 → "1.5M", and only when nothing is lost by it. */
export function shortLimit(n: number): string {
  if (n >= 1e6 && n % 1e4 === 0) return `${n / 1e6}M`;
  if (n >= 1e3 && n % 10 === 0) return `${n / 1e3}k`;
  return String(n);
}
export const limitText = (n: number) => (n === 0 ? "No limit" : shortLimit(n));
