import { Bot } from "lucide-react";

/** A sign tile: two lines of a passage and the violet marker that cites it. */
export function Logo({ name = "OpenRAG" }: { name?: string }) {
  return (
    <span className="logo">
      <svg viewBox="0 0 28 28" aria-hidden="true">
        <rect className="logo-tile" width="28" height="28" rx="7" />
        <path className="logo-lines" d="M8 10h12M8 15.5h7" />
        <circle className="logo-dot" cx="19.5" cy="18.5" r="3.6" />
      </svg>
      {name}
    </span>
  );
}

/** The violet pictogram that marks anything belonging to an agent. */
export const AgentMark = () => <span className="pict pict-agent" aria-hidden="true"><Bot /></span>;
