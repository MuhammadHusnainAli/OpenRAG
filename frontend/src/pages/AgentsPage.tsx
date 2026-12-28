import { Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useAction, useAgents } from "../api/queries";
import type { Agent } from "../api/types";
import { errorText, formatDate } from "../lib";
import { Badge, Button, Dialog, Empty, LoadError, Skeleton, TextArea, TextField } from "../ui";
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
    <div className="table-scroll">
      <table className="table">
        <thead><tr><th>Name</th><th>Status</th>{owned && <th className="wide-only">Access</th>}<th className="wide-only">Updated</th><th><span className="sr">Actions</span></th></tr></thead>
        <tbody>
          {agents.map((a) => (
            <tr key={a.id}>
              <td className="cell-main">
                <Link to={owned ? `/agents/${a.id}` : `/agents/${a.id}/chat`}>{a.name}</Link>
                {a.description && <span>{a.description}</span>}
              </td>
              <td>{a.default_version_id ? <Badge tone="good">Live</Badge> : <Badge>Not live</Badge>}</td>
              {owned && <td className="wide-only">{VISIBILITY[a.visibility]}</td>}
              <td className="num wide-only">{formatDate(a.updated_at)}</td>
              <td className="cell-end">{a.default_version_id && <Link className="btn btn-secondary btn-sm" to={`/agents/${a.id}/chat`}>Chat</Link>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CreateAgent({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const create = useAction((body: object) => api<Agent>("POST", "/api/agents", body), [["agents"]]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Create agent">
      <form onSubmit={(e) => {
        e.preventDefault();
        create.mutate({ name: name.trim(), description: description.trim() || null }, { onSuccess: (a) => navigate(`/agents/${a.id}`) });
      }}>
        <TextField label="Name" required maxLength={150} autoFocus value={name} onChange={(e) => setName(e.target.value)} error={create.error && errorText(create.error)} />
        <TextArea label="Description" rows={2} maxLength={2000} hint="People see this before they start a chat." value={description} onChange={(e) => setDescription(e.target.value)} />
        <div className="actions"><Button type="submit" variant="primary" busy={create.isPending} disabled={!name.trim()}>Create agent</Button></div>
      </form>
    </Dialog>
  );
}
