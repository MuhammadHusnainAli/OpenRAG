import { BookOpen, ChevronRight, CircleAlert, FileStack, Hash, LoaderCircle, Search, ShieldCheck } from "lucide-react";
import type { Step } from "../api/types";

const VERBS: Record<string, [running: string, done: string, icon: typeof Search]> = {
  search_documents: ["Searching", "Searched", Search],
  count_documents: ["Counting", "Counted", Hash],
  list_documents: ["Listing", "Listed", FileStack],
  read_document: ["Reading", "Read", BookOpen],
  check_answer: ["Checking", "Checked", ShieldCheck],
};

function Row({ step }: { step: Step }) {
  const [running, done, Icon] = VERBS[step.tool] ?? ["Running", "Ran", Search];
  const Glyph = step.status === "running" ? LoaderCircle : step.status === "failed" ? CircleAlert : Icon;
  return (
    <li className={`step step-${step.status}`}>
      <Glyph className={step.status === "running" ? "spin" : undefined} aria-hidden />
      <span className="step-label">
        {step.status === "running" ? running : done}{" "}
        {step.tool === "search_documents" ? <q>{step.label}</q> : step.label.toLowerCase()}
      </span>
      {step.detail && <span className="step-detail">{step.detail}</span>}
    </li>
  );
}

/** What the agent did. Open while it works, one line once there is an answer to read. */
export function Steps({ steps, live }: { steps: Step[]; live?: boolean }) {
  if (!steps.length) return null;
  const list = <ol className="steps">{steps.map((s) => <Row key={s.id} step={s} />)}</ol>;
  if (live) return <div aria-live="polite">{list}</div>;
  const failed = steps.filter((s) => s.status === "failed").length;
  return (
    <details className="trace trace-agent">
      <summary>
        <ChevronRight aria-hidden />
        {steps.length === 1 ? "1 research step" : `${steps.length} research steps`}
        {failed > 0 && `, ${failed} failed`}
      </summary>
      {list}
    </details>
  );
}
