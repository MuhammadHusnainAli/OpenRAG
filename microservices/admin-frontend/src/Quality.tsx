import { useState } from "react";
import { api } from "@openrag/frontend/src/api/client";
import { useAction } from "@openrag/frontend/src/api/queries";
import { errorText, formatTime } from "@openrag/frontend/src/lib";
import { Badge, Button, Select, TextArea, useToast } from "@openrag/frontend/src/ui";
import { Loaded } from "./Loaded";
import { useFeedback, useGuardrails } from "./queries";
import type { FeedbackItem } from "./types";

const VIEWS: Record<string, [label: string, query: string]> = {
  open: ["Not helpful, no correction yet", "rating=-1&open_only=true"],
  bad: ["Not helpful", "rating=-1"],
  good: ["Helpful", "rating=1"],
  all: ["All ratings", ""],
};
const PAGE = 50;
const MOST = 200;   // what the API returns at once
const More = ({ shown, limit, onMore }: { shown: number; limit: number; onMore: () => void }) =>
  shown >= limit && limit < MOST ? <div className="actions actions-start"><Button onClick={onMore}>Show more</Button></div> : null;

export function FeedbackTab() {
  const [view, setView] = useState("open");
  const [limit, setLimit] = useState(PAGE);
  const items = useFeedback(`${VIEWS[view]?.[1]}&limit=${limit}`);
  return (
    <>
      <p className="muted">Write the right answer once. It goes into the library as a verified document, and later answers use it first.</p>
      <div className="narrow-field">
        <Select label="Show" value={view} onChange={(e) => { setView(e.target.value); setLimit(PAGE); }}>
          {Object.entries(VIEWS).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
        </Select>
      </div>
      <Loaded query={items}>{(list) => list.length ? (
        <ul className="reviews">{list.map((f) => <Review key={f.id} item={f} />)}</ul>
      ) : <p className="muted">Nothing here.</p>}</Loaded>
      <More shown={items.data?.length ?? 0} limit={limit} onMore={() => setLimit(limit + PAGE)} />
    </>
  );
}

function Review({ item }: { item: FeedbackItem }) {
  const toast = useToast();
  const [writing, setWriting] = useState(false);
  const [answer, setAnswer] = useState("");
  const save = useAction(() => api("PUT", `/api/admin/feedback/${item.id}/correction`, { answer: answer.trim() }), [["admin", "feedback"], ["docs"]]);
  return (
    <li>
      <h3>{item.question ?? "Question no longer available"}</h3>
      <p className="muted fine">
        {item.rating === 1 ? "Helpful" : "Not helpful"}, {item.user}, <time dateTime={item.created_at}>{formatTime(item.created_at)}</time>
        {item.correction_id && <> <Badge tone="good">Corrected</Badge></>}
      </p>
      {item.comment && <p>“{item.comment}”</p>}
      <details><summary>Answer they got</summary><p className="prompt">{item.answer}</p></details>
      {item.from_agent ? <p className="muted fine">A custom agent answered. Fix its documents or instructions instead.</p> : writing ? (
        <form onSubmit={(e) => {
          e.preventDefault();
          save.mutate(undefined, { onSuccess: () => { setWriting(false); setAnswer(""); toast("Saved. It is used as soon as it has been read."); } });
        }}>
          <TextArea label="The right answer" rows={4} maxLength={20000} required value={answer} onChange={(e) => setAnswer(e.target.value)}
            hint="Everyone in the company can find this text." error={save.error && errorText(save.error)} />
          <div className="actions actions-start">
            <Button type="submit" variant="primary" busy={save.isPending} disabled={!answer.trim()}>Save to library</Button>
            <Button onClick={() => setWriting(false)}>Cancel</Button>
          </div>
        </form>
      ) : item.question && item.rating === -1 && (
        <div className="actions actions-start"><Button size="sm" onClick={() => setWriting(true)}>{item.correction_id ? "Replace the correction" : "Write the right answer"}</Button></div>
      )}
    </li>
  );
}

const KINDS: Record<string, string> = {
  prompt_attack: "Refused a question that tried to override the rules",
  document_instructions: "A document tries to give the AI orders",
  unsupported_answer: "An answer wasn't backed by its sources",
  withheld_answer: "Held back an answer that its sources didn't back",
  harmful_question: "Refused a harmful request",
  blocked_topic: "Refused a question about a blocked topic",
};

export function GuardrailsTab() {
  const [limit, setLimit] = useState(PAGE);
  const events = useGuardrails(limit);
  return (
    <>
      <Loaded query={events}>{(list) => list.length ? (
        <ul className="reviews">{list.map((e) => (
          <li key={e.id}>
            <h3>{KINDS[e.kind] ?? e.kind}</h3>
            <p className="muted fine">{e.user && `${e.user}, `}<time dateTime={e.created_at}>{formatTime(e.created_at)}</time></p>
            <p>{e.detail}</p>
          </li>
        ))}</ul>
      ) : <p className="muted">No events yet. Refused questions, suspicious documents and unsupported answers are listed here.</p>}</Loaded>
      <More shown={events.data?.length ?? 0} limit={limit} onMore={() => setLimit(limit + PAGE)} />
    </>
  );
}
