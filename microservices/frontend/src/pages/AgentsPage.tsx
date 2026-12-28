import { Library, MessageSquare, Plus, Rocket, ScrollText } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAction, useAgents } from "../api/queries";
import type { Agent } from "../api/types";
import { errorText, formatDate } from "../lib";
import { Badge, Button, Dialog, Empty, LoadError, Skeleton, TextArea, TextField } from "../ui";
import { AgentAvatar } from "../ui/Logo";
import { MenuButton } from "./Shell";

const VISIBILITY = { private: "Only you", restricted: "Invited people", public: "Anyone with the link" };

export function AgentsPage() {
  const mine = useAgents("mine");
  const shared = useAgents("shared");
  const [creating, setCreating] = useState(false);
  const create = <Button variant="primary" onClick={() => setCreating(true)}><Plus aria-hidden />Create agent</Button>;
  return (
    <div className="page">
      <header className="page-head"><MenuButton /><h1>Agents</h1>{!!mine.data?.length && create}</header>
      {mine.isPending && <Skeleton lines={4} />}
      {mine.error && <LoadError error={errorText(mine.error)} retry={() => mine.refetch()} />}
      {mine.data?.length === 0 && (
        <Empty title="Turn documents into an agent" action={create}>
          An agent has its own documents and instructions. Test it privately, then share it with
          colleagues or publish a link.
        </Empty>
      )}
      {!!mine.data?.length && <AgentTable agents={mine.data} owned />}
      {!!shared.data?.length && (
        <section className="block"><h2>Shared with you</h2><AgentTable agents={shared.data} /></section>
      )}
      <CreateAgent open={creating} onOpenChange={setCreating} />
    </div>
  );
}

function AgentTable({ agents, owned }: { agents: Agent[]; owned?: boolean }) {
  return (
    <ul className="agent-grid">
      {agents.map((a) => {
        const live = !!a.default_version_id;
        return (
          <li key={a.id} className="agent-card">
            <div className="agent-card-top">
              <AgentAvatar name={a.name} live={live} size="lg" />
              {live ? <Badge tone="good">Live</Badge> : <Badge>Not live</Badge>}
            </div>
            <h3><Link className="agent-card-link" to={owned ? `/agents/${a.id}` : `/agents/${a.id}/chat`}>{a.name}</Link></h3>
            <p className="agent-card-desc">{a.description || "No description yet."}</p>
            <dl className="agent-card-facts">
              {owned && <div><dt>Access</dt><dd>{VISIBILITY[a.visibility]}</dd></div>}
              <div><dt>Updated</dt><dd className="num">{formatDate(a.updated_at)}</dd></div>
            </dl>
            {live && <Link className="btn btn-secondary btn-sm agent-card-chat" to={`/agents/${a.id}/chat`}><MessageSquare aria-hidden />Chat</Link>}
          </li>
        );
      })}
    </ul>
  );
}

const NEXT: [icon: typeof Plus, title: string, text: string][] = [
  [Library, "Add documents", "Its knowledge, and the only thing it answers from."],
  [ScrollText, "Write instructions", "Who it helps and how it answers."],
  [Rocket, "Test, then go live", "Try it privately, deploy when it answers well."],
];

function CreateAgent({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const create = useAction((body: object) => api<Agent>("POST", "/api/agents", body), [["agents"]]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Create agent" wide>
      <div className="create-agent">
        <form onSubmit={(e) => {
          e.preventDefault();
          create.mutate({ name: name.trim(), description: description.trim() || null }, { onSuccess: (a) => navigate(`/agents/${a.id}`) });
        }}>
          <TextField label="Name" required maxLength={150} autoFocus placeholder="HR policy guide" value={name} onChange={(e) => setName(e.target.value)} error={create.error && errorText(create.error)} />
          <TextArea label="Description" rows={3} maxLength={2000} placeholder="Answers questions about leave, travel and expenses." hint="People see this before they start a chat." value={description} onChange={(e) => setDescription(e.target.value)} />
          <div className="actions"><Button type="submit" variant="primary" busy={create.isPending} disabled={!name.trim()}>Create agent</Button></div>
        </form>
        <aside className="create-preview" aria-label="Preview">
          <div className="agent-card agent-card-preview">
            <div className="agent-card-top"><AgentAvatar name={name || "Agent"} size="lg" /><Badge>Not live</Badge></div>
            <h3>{name.trim() || "Your agent"}</h3>
            <p className="agent-card-desc">{description.trim() || "Its description appears here."}</p>
          </div>
          <ol className="create-next">
            {NEXT.map(([Icon, title, text]) => (
              <li key={title}><span className="pict" aria-hidden><Icon /></span><span><strong>{title}</strong><span>{text}</span></span></li>
            ))}
          </ol>
        </aside>
      </div>
    </Dialog>
  );
}
