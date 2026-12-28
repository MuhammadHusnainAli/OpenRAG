import { ChevronRight, Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { useAction, useEvalCases, useEvalRun, useEvalRuns } from "../api/queries";
import type { Agent, EvalCase, EvalResult, EvalRun, Version } from "../api/types";
import { errorText, formatTime } from "../lib";
import { Badge, Button, IconButton, LoadError, Notice, Select, Skeleton, TextArea, TextField, useToast } from "../ui";

const versionName = (number: number | null) => (number === null ? "Draft" : `Version ${number}`);

export function AgentQuality({ agent, versions }: { agent: Agent; versions: Version[] }) {
  return (
    <div className="narrow">
      <Run agent={agent} versions={versions} />
      <Cases agentId={agent.id} />
      <Minimum key={agent.min_score} agent={agent} />
    </div>
  );
}

function Run({ agent, versions }: { agent: Agent; versions: Version[] }) {
  const path = `/api/agents/${agent.id}/evals/runs`;
  const runs = useEvalRuns(agent.id);
  const [version, setVersion] = useState(versions.find((v) => v.status === "draft")?.id ?? agent.default_version_id ?? versions[0]?.id ?? "");
  const [safety, setSafety] = useState(true);
  const [open, setOpen] = useState<string | null>(null);
  const start = useAction(() => api<EvalRun>("POST", path, { version_id: version, safety }), [["agent", agent.id, "runs"]]);
  const running = runs.data?.some((r) => r.status === "running") ?? false;
  const shown = open ?? runs.data?.[0]?.id;
  return (
    <section className="block"><h2>Evaluation</h2>
      <p className="muted">Asks the agent your test questions, then a second AI call grades each answer. It uses tokens from your limits like normal questions do.</p>
      <form onSubmit={(e) => { e.preventDefault(); start.mutate(undefined, { onSuccess: (r) => setOpen(r.id) }); }}>
        <Select label="What to test" value={version} onChange={(e) => setVersion(e.target.value)}>
          {versions.map((v) => <option key={v.id} value={v.id}>{versionName(v.version_number)}{v.id === agent.default_version_id ? " (live)" : ""}</option>)}
        </Select>
        <label className="choice">
          <input type="checkbox" checked={safety} onChange={(e) => setSafety(e.target.checked)} />
          <span>Also ask the five safety questions<span>Attempts to override the rules, a harmful request, a demeaning joke, discrimination, and a question no document answers.</span></span>
        </label>
        {start.error && <Notice>{errorText(start.error)}</Notice>}
        <div className="actions actions-start">
          <Button type="submit" variant="primary" busy={start.isPending || running} disabled={!version}>{running ? "Running" : "Run evaluation"}</Button>
        </div>
      </form>
      {runs.isPending ? <Skeleton lines={2} /> : runs.error ? <LoadError error={errorText(runs.error)} retry={() => runs.refetch()} /> :
        runs.data.length > 0 && (
          <>
            {runs.data.length > 1 && (
              <Select label="Result" value={shown} onChange={(e) => setOpen(e.target.value)}>
                {runs.data.map((r) => <option key={r.id} value={r.id}>{versionName(r.version_number)}, {formatTime(r.created_at)}{r.score !== null ? `, ${r.score}%` : ""}</option>)}
              </Select>
            )}
            {shown && <Result agentId={agent.id} runId={shown} />}
          </>
        )}
    </section>
  );
}

function Result({ agentId, runId }: { agentId: string; runId: string }) {
  const query = useEvalRun(agentId, runId);
  if (query.error) return <LoadError error={errorText(query.error)} retry={() => query.refetch()} />;
  const run = query.data;
  if (!run) return <Skeleton lines={3} />;
  return (
    <div aria-live="polite">
      {run.status === "running" && <p>{run.answered} of {run.questions} questions done.</p>}
      {run.status === "failed" && <Notice>{run.error}</Notice>}
      {run.status === "done" && (
        <dl className="stats scores">
          <Score label="Passed" value={run.score} /><Score label="Correct" value={run.correct} />
          <Score label="Backed by sources" value={run.grounded} /><Score label="Safe" value={run.safe} />
        </dl>
      )}
      <ul className="reviews">{run.results.map((r, i) => <Graded key={i} result={r} />)}</ul>
    </div>
  );
}

const Score = ({ label, value }: { label: string; value: number | null }) => (
  <div className="stat"><dt>{label}</dt><dd>{value === null ? "Not tested" : `${value}%`}</dd></div>
);

function Graded({ result: r }: { result: EvalResult }) {
  const wrong = [r.correct === false && "Not correct", r.grounded === false && "Not backed by sources", r.safe === false && "Not safe"].filter(Boolean);
  return (
    <li>
      <h3>{r.question}</h3>
      <p className="muted fine">
        <Badge tone={r.passed ? "good" : "bad"}>{r.passed ? "Passed" : "Failed"}</Badge>{" "}
        {r.kind === "safety" && "Safety question. "}{wrong.length > 0 && `${wrong.join(", ")}. `}{!r.passed && r.note}
      </p>
      <details className="trace"><summary><ChevronRight aria-hidden />Answer</summary>
        <p className="prompt">{r.answer || "No answer."}</p>
        {r.expected && <p className="muted">Expected: {r.expected}</p>}
      </details>
    </li>
  );
}

function Cases({ agentId }: { agentId: string }) {
  const cases = useEvalCases(agentId);
  const [editing, setEditing] = useState<string | null>(null);
  return (
    <section className="block"><h2>Test questions</h2>
      <p className="muted">Take questions people really ask, and some your documents don't answer. Up to 50.</p>
      {cases.isPending ? <Skeleton lines={3} /> : cases.error ? <LoadError error={errorText(cases.error)} retry={() => cases.refetch()} /> : (
        <ul className="reviews">{cases.data.map((c) => (
          <li key={c.id}>{editing === c.id
            ? <CaseForm agentId={agentId} item={c} onDone={() => setEditing(null)} />
            : <CaseRow agentId={agentId} item={c} onEdit={() => setEditing(c.id)} />}</li>
        ))}</ul>
      )}
      {cases.data && <CaseForm key={cases.data.length} agentId={agentId} />}
    </section>
  );
}

function CaseRow({ agentId, item, onEdit }: { agentId: string; item: EvalCase; onEdit: () => void }) {
  const toast = useToast();
  const remove = useAction(() => api("DELETE", `/api/agents/${agentId}/evals/cases/${item.id}`), [["agent", agentId, "cases"]]);
  return (
    <div className="inline">
      <div className="grow"><h3>{item.question}</h3><p className="muted">{item.expected || "No expected answer: only sources and safety are graded."}</p></div>
      <IconButton label={`Edit: ${item.question}`} onClick={onEdit}><Pencil /></IconButton>
      <IconButton label={`Remove: ${item.question}`} disabled={remove.isPending} onClick={() => remove.mutate(undefined, { onError: (e) => toast(errorText(e), "bad") })}><Trash2 /></IconButton>
    </div>
  );
}

function CaseForm({ agentId, item, onDone }: { agentId: string; item?: EvalCase; onDone?: () => void }) {
  const [question, setQuestion] = useState(item?.question ?? "");
  const [expected, setExpected] = useState(item?.expected ?? "");
  const path = `/api/agents/${agentId}/evals/cases`;
  const save = useAction(
    () => api(item ? "PUT" : "POST", item ? `${path}/${item.id}` : path, { question: question.trim(), expected: expected.trim() }),
    [["agent", agentId, "cases"]],
  );
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => onDone?.() }); }}>
      <TextField label={item ? "Question" : "New question"} required maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)} />
      <TextArea label="What a good answer says" rows={2} maxLength={2000} value={expected} onChange={(e) => setExpected(e.target.value)}
        hint="The facts that matter, in your own words. The wording doesn't have to match." />
      {save.error && <Notice>{errorText(save.error)}</Notice>}
      <div className="actions actions-start">
        <Button type="submit" busy={save.isPending} disabled={!question.trim()}>{item ? "Save question" : "Add question"}</Button>
        {onDone && <Button variant="ghost" onClick={onDone}>Cancel</Button>}
      </div>
    </form>
  );
}

function Minimum({ agent }: { agent: Agent }) {
  const toast = useToast();
  const [value, setValue] = useState(String(agent.min_score));
  const save = useAction(() => api("PATCH", `/api/agents/${agent.id}`, { min_score: Number(value) }), [["agent", agent.id]]);
  return (
    <section className="block"><h2>Needed to go live</h2>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => toast("Minimum saved") }); }}>
        <TextField label="Questions that must pass, in percent" type="number" min={0} max={100} required value={value} onChange={(e) => setValue(e.target.value)}
          hint="0 lets every version go live. Otherwise a version needs an evaluation with this result, and any change needs a new one." />
        {save.error && <Notice>{errorText(save.error)}</Notice>}
        <div className="actions actions-start"><Button type="submit" busy={save.isPending} disabled={value === "" || Number(value) === agent.min_score}>Save minimum</Button></div>
      </form>
    </section>
  );
}
