import { ChevronRight, Library, MessageCircleQuestion, ScrollText, Search, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { docsPath, useAction, useAgent, useConfig, useDocs, useGrants, useModels, useVersions } from "../api/queries";
import type { Agent, Guardrails, SearchHit, Version, Visibility } from "../api/types";
import { acceptOf, DocumentList, DropZone, useUploader } from "../chat/Documents";
import { Hits } from "../chat/Evidence";
import { cx, errorText, formatDate, formatTime } from "../lib";
import {
  Badge, Button, Confirm, CopyButton, Dialog, Empty, IconButton, LoadError, Notice, Select, Skeleton, TabPanel, Tabs,
  TextArea, TextField, useToast,
} from "../ui";
import { GUARDRAILS } from "../ui/guardrails";
import { AgentChat } from "./AgentChatPage";
import { AgentQuality } from "./AgentQuality";
import { FilePick } from "./ChatPage";
import { AgentAvatar } from "../ui/Logo";
import { BackButton } from "./Shell";

export function AgentPage() {
  const { id = "" } = useParams();
  const agent = useAgent(id);
  const versions = useVersions(id);
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "build";
  const error = agent.error ?? versions.error;
  if (error instanceof ApiError && error.status === 404) {
    return <Empty title="This agent doesn't exist" action={<Link className="btn btn-secondary" to="/agents">All agents</Link>} />;
  }
  if (error) return <div className="page"><LoadError error={errorText(error)} retry={() => { void agent.refetch(); void versions.refetch(); }} /></div>;
  if (!agent.data || !versions.data) return <div className="page"><Skeleton lines={6} /></div>;

  const draft = versions.data.find((v) => v.status === "draft");
  const live = versions.data.find((v) => v.id === agent.data.default_version_id);
  return (
    <div className="builder">
      <header className="bar agent-bar">
        <BackButton />
        <AgentAvatar name={agent.data.name} live={!!live} />
        <h1 className="bar-title">{agent.data.name}</h1>
        {live ? <Badge tone="good">Version {live.version_number} live</Badge> : <Badge>Not live</Badge>}
        <span className="grow" />
        {live && <Link className="btn btn-secondary btn-sm" to={`/agents/${id}/chat`}>Open chat</Link>}
        {draft && <Deploy agent={agent.data} />}
      </header>
      <Tabs label="Agent" value={tab} onChange={(v) => setParams({ tab: v }, { replace: true })}
        tabs={[
          { value: "build", label: "Build" }, { value: "quality", label: "Quality" }, { value: "versions", label: "Versions" },
          { value: "sharing", label: "Sharing" }, { value: "settings", label: "Details" },
        ]}>
        <TabPanel value="build">
          {draft ? <Build key={draft.id} agent={agent.data} draft={draft} /> : <NoDraft agentId={id} live={live} />}
        </TabPanel>
        <TabPanel value="quality"><AgentQuality agent={agent.data} versions={versions.data} /></TabPanel>
        <TabPanel value="versions"><Versions agent={agent.data} versions={versions.data} /></TabPanel>
        <TabPanel value="sharing"><Sharing key={agent.data.visibility} agent={agent.data} /></TabPanel>
        <TabPanel value="settings"><Details agent={agent.data} /></TabPanel>
      </Tabs>
    </div>
  );
}

const countRules = (g: Guardrails) => GUARDRAILS.filter(([key]) => g[key]).length + (g.blocked_topics.length ? 1 : 0);
function describeRules(g: Guardrails): string {
  const parts: string[] = GUARDRAILS.filter(([key]) => g[key]).map(([, title]) => title);
  if (g.blocked_topics.length) parts.push(`Doesn't talk about: ${g.blocked_topics.join(", ")}`);
  return parts.length ? `Added guardrails: ${parts.join(". ")}.` : "No guardrails beyond the company's.";
}

function NoDraft({ agentId, live }: { agentId: string; live?: Version }) {
  const start = useAction(() => api("POST", `/api/agents/${agentId}/draft`), [["agent", agentId]]);
  return (
    <Empty title="No changes in progress" action={
      <Button variant="primary" busy={start.isPending} onClick={() => start.mutate(undefined)}>Start a new draft</Button>
    }>
      {start.error ? errorText(start.error) : `A draft copies the latest version, documents included. ${live ? `People keep using version ${live.version_number} until you deploy.` : ""}`}
    </Empty>
  );
}

function Build({ agent, draft }: { agent: Agent; draft: Version }) {
  const toast = useToast();
  const config = useConfig().data;
  const models = useModels().data;
  const listPath = `/api/agents/${agent.id}/versions/${draft.id}/knowledge`;
  const docs = useDocs(listPath);
  const uploader = useUploader();
  const [prompt, setPrompt] = useState(draft.system_prompt);
  const [model, setModel] = useState(draft.model ?? "");
  const [rules, setRules] = useState(draft.guardrails);
  const [topics, setTopics] = useState(draft.guardrails.blocked_topics.join("\n"));
  const guardrails: Guardrails = { ...rules, blocked_topics: topics.split("\n").map((t) => t.trim()).filter(Boolean) };
  const dirty = prompt !== draft.system_prompt || model !== (draft.model ?? "") || JSON.stringify(guardrails) !== JSON.stringify(draft.guardrails);
  const save = useAction(
    () => api("PATCH", `/api/agents/${agent.id}/draft`, { system_prompt: prompt, model: model.trim(), guardrails }),
    [["agent", agent.id]],
  );
  const addFiles = (files: File[]) => void uploader.add(files, () => Promise.resolve(docsPath.agent(agent.id)));
  const known = docs.data ?? [];
  const defaultModel = `Server default${models ? ` (${models.default})` : ""}`;
  const ready = known.filter((d) => d.status === "ready").length;
  return (
    <div className="split">
      <DropZone className="split-form" onFiles={addFiles}>
        <form className="build" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => toast("Draft saved") }); }}>
          <section className="build-card">
            <header className="build-head">
              <span className="pict pict-agent" aria-hidden><ScrollText /></span>
              <div><h2>Instructions</h2><p>Who it helps, what it covers and how it answers.</p></div>
            </header>
            {!prompt.trim() && (
              <div className="starters" role="group" aria-label="Start from an example">
                <span className="muted">Start from</span>
                {STARTERS.map(([label, text]) => (
                  <button key={label} type="button" className="starter" onClick={() => setPrompt(text)}>{label}</button>
                ))}
              </div>
            )}
            <TextArea label="Instructions" rows={9} maxLength={20000} value={prompt} onChange={(e) => setPrompt(e.target.value)}
              placeholder="You help new employees understand our HR policies. Keep answers short and name the policy section."
              hint="Role, audience and tone. Citing sources and staying within the documents is always on." />
            {models?.allowed.length ? (
              <Select label="Model" value={model} onChange={(e) => setModel(e.target.value)}>
                <option value="">{defaultModel}</option>
                {models.allowed.map((m) => <option key={m} value={m}>{m}</option>)}
              </Select>
            ) : (
              <TextField label="Model" value={model} maxLength={128} placeholder={defaultModel} onChange={(e) => setModel(e.target.value)}
                hint={models && `Leave empty for the default, or enter another ${models.provider}/ model.`} />
            )}
          </section>
          <section className="build-card">
            <header className="build-head">
              <span className="pict" aria-hidden><ShieldCheck /></span>
              <div><h2>Guardrails{countRules(guardrails) > 0 && <span className="build-count">{countRules(guardrails)} added</span>}</h2>
                <p>Added to what your company's admin switched on. An agent can be stricter than the company, not looser.</p></div>
            </header>
            <details className="trace"><summary><ChevronRight aria-hidden />Choose guardrails</summary>
              <div className="rules">
                <fieldset className="choices"><legend className="sr">Guardrails</legend>
                  {GUARDRAILS.map(([key, title, text]) => (
                    <label key={key} className="choice">
                      <input type="checkbox" checked={rules[key]} onChange={(e) => setRules({ ...rules, [key]: e.target.checked })} />
                      <span>{title}<span>{text}</span></span>
                    </label>
                  ))}
                </fieldset>
                <TextArea label="Topics it doesn't talk about" rows={3} value={topics} onChange={(e) => setTopics(e.target.value)}
                  placeholder={"Salaries of other people\nLegal advice"} hint="One per line, at most 20. Every question is checked with a short AI call first." />
                <TextArea label="What it says instead" rows={2} maxLength={500} value={rules.refusal} onChange={(e) => setRules({ ...rules, refusal: e.target.value })}
                  hint="For blocked topics and answers without support. Empty uses a standard sentence in English." />
              </div>
            </details>
          </section>
          {save.error && <Notice>{errorText(save.error)}</Notice>}
          <div className={cx("save-bar", dirty && "save-bar-dirty")}>
            <span className="muted">{dirty ? "You have unsaved changes" : "All changes saved"}</span>
            <Button type="submit" variant="primary" disabled={!dirty} busy={save.isPending}>Save draft</Button>
          </div>
        </form>
        <section className="build-card">
          <header className="build-head">
            <span className="pict" aria-hidden><Library /></span>
            <div><h2>Knowledge</h2><p>The agent answers only from documents you add here. Drop files anywhere on this side.</p></div>
            <FilePick accept={acceptOf(config?.upload_extensions)} onFiles={addFiles}>Add documents</FilePick>
          </header>
          {docs.isPending ? <Skeleton /> : docs.error ? <LoadError error={errorText(docs.error)} retry={() => docs.refetch()} /> :
            known.length + uploader.pending.length === 0 ? (
              <p className="build-empty">No documents yet. PDF, Word, PowerPoint, Excel, CSV, HTML, Markdown and text work.</p>
            ) : (
              <DocumentList docs={known} pending={uploader.pending} basePath={docsPath.agent(agent.id)} />
            )}
        </section>
        <Suggested key={agent.starter_questions.join("\n")} agent={agent} />
        {ready > 0 && <Retrieval agentId={agent.id} versionId={draft.id} />}
      </DropZone>
      <div className="split-chat">
        <AgentChat agentId={agent.id} agent={agent} owned versionId={draft.id} header={<h2 className="bar-title">Test chat</h2>} />
      </div>
    </div>
  );
}

const STARTERS: [label: string, text: string][] = [
  ["HR helper", "You help employees understand our HR policies: leave, benefits, travel and expenses. Answer in two or three short sentences, name the policy and section, and say who to contact when the documents don't cover a question."],
  ["Support desk", "You help customers solve problems with our products using the manuals and help articles. Give numbered steps, keep a friendly tone, and suggest contacting support when the documents don't have the answer."],
  ["Policy lookup", "You find exact rules in our policies and contracts. Quote the relevant wording, give the document and section, and never guess beyond what the text says."],
];

/** Not part of a version: saved at once, and shown to everyone who opens the agent. */
function Suggested({ agent }: { agent: Agent }) {
  const toast = useToast();
  const initial = [...agent.starter_questions, "", "", "", ""].slice(0, 4);
  const [questions, setQuestions] = useState(initial);
  const dirty = questions.join("\n") !== initial.join("\n");
  const save = useAction(
    () => api("PATCH", `/api/agents/${agent.id}`, { starter_questions: questions.map((q) => q.trim()).filter(Boolean) }),
    [["agent", agent.id], ["agents"]],
  );
  return (
    <form className="build-card" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => toast("Suggested questions saved") }); }}>
      <header className="build-head">
        <span className="pict" aria-hidden><MessageCircleQuestion /></span>
        <div><h2>Suggested questions</h2><p>Shown when someone opens the agent, so they know what to ask. Click one to try it.</p></div>
      </header>
      <ol className="suggest-edit">
        {questions.map((q, i) => (
          <li key={i}>
            <input className="input" aria-label={`Suggested question ${i + 1}`} maxLength={200} value={q}
              placeholder={SUGGEST_EXAMPLES[i]} onChange={(e) => setQuestions(questions.map((x, j) => (j === i ? e.target.value : x)))} />
          </li>
        ))}
      </ol>
      {save.error && <Notice>{errorText(save.error)}</Notice>}
      <div className="actions actions-start">
        <Button type="submit" variant={dirty ? "primary" : "secondary"} busy={save.isPending} disabled={!dirty}>Save questions</Button>
      </div>
    </form>
  );
}

const SUGGEST_EXAMPLES = [
  "How many days of annual leave do I get?",
  "What can I claim for a business trip?",
  "How do I request parental leave?",
  "Who approves overtime?",
];

function Retrieval({ agentId, versionId }: { agentId: string; versionId: string }) {
  const [query, setQuery] = useState("");
  const search = useAction((q: string) =>
    api<SearchHit[]>("POST", `/api/agents/${agentId}/versions/${versionId}/search`, { query: q, top_k: 5 }));
  return (
    <section className="build-card">
      <header className="build-head">
        <span className="pict" aria-hidden><Search /></span>
        <div><h2>Check what it finds</h2><p>See the passages behind a question without using the model.</p></div>
      </header>
      <form className="inline" onSubmit={(e) => { e.preventDefault(); search.mutate(query.trim()); }}>
        <input className="input" aria-label="Question to look up" placeholder="A question your users might ask" required maxLength={2000} value={query} onChange={(e) => setQuery(e.target.value)} />
        <Button type="submit" busy={search.isPending} disabled={!query.trim()}><Search aria-hidden />Find passages</Button>
      </form>
      {search.error && <Notice>{errorText(search.error)}</Notice>}
      {search.data && (search.data.length ? <Hits hits={search.data} /> : <p className="muted">Nothing matched.</p>)}
    </section>
  );
}

function Deploy({ agent }: { agent: Agent }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const deploy = useAction(
    (mode: "test" | "live") => api<Version>("POST", `/api/agents/${agent.id}/deploy`, { mode, change_summary: note.trim() || null }),
    [["agent", agent.id], ["agents"]],
  );
  const run = (mode: "test" | "live") => deploy.mutate(mode, {
    onSuccess: (v) => { setOpen(false); toast(mode === "live" ? `Version ${v.version_number} is live` : `Version ${v.version_number} saved for testing`); },
  });
  return (
    <>
      <Button variant="primary" size="sm" onClick={() => setOpen(true)}>Deploy</Button>
      <Dialog open={open} onOpenChange={setOpen} title="Deploy this draft" description="It becomes a numbered version that can't be edited. Save your changes first.">
        <TextArea label="What changed" rows={3} maxLength={1000} hint="Shown in the version history." value={note} onChange={(e) => setNote(e.target.value)} error={deploy.error && errorText(deploy.error)} />
        <div className="actions">
          <Button disabled={deploy.isPending} onClick={() => run("test")}>Save as test version</Button>
          <Button variant="primary" busy={deploy.isPending} onClick={() => run("live")}>Go live</Button>
        </div>
      </Dialog>
    </>
  );
}

function Versions({ agent, versions }: { agent: Agent; versions: Version[] }) {
  const toast = useToast();
  const promote = useAction((id: string) => api("POST", `/api/agents/${agent.id}/versions/${id}/promote`), [["agent", agent.id], ["agents"]]);
  const published = versions.filter((v) => v.version_number !== null);
  if (!published.length) return <Empty title="No versions yet">Deploy the draft to create the first one. Every deployment is kept, so you can always go back.</Empty>;
  return (
    <ol className="versions">
      {published.map((v) => {
        const live = v.id === agent.default_version_id;
        return (
          <li key={v.id} className={cx("version", live && "version-live")}>
            <div className="version-head">
              <h2>Version {v.version_number}</h2>
              {live ? <Badge tone="good">Live</Badge> : v.status === "test" && <Badge>Test</Badge>}
              <time dateTime={v.published_at ?? v.created_at}>{formatTime(v.published_at ?? v.created_at)}</time>
              <span className="grow" />
              {!live && (
                <Confirm trigger={<Button size="sm">Make live</Button>} title={`Make version ${v.version_number} live?`}
                  body="Everyone with access uses it from their next question." action={`Make version ${v.version_number} live`}
                  onConfirm={() => promote.mutate(v.id, { onSuccess: () => toast(`Version ${v.version_number} is live`), onError: (e) => toast(errorText(e), "bad") })} />
              )}
            </div>
            <p>{v.change_summary}</p>
            <details className="trace"><summary><ChevronRight aria-hidden />Instructions, model and guardrails</summary>
              <p className="muted">{v.model ?? "Server default model"}</p>
              <p className="muted">{describeRules(v.guardrails)}</p>
              <pre className="prompt">{v.system_prompt || "No instructions."}</pre>
            </details>
          </li>
        );
      })}
    </ol>
  );
}

const ACCESS: [Visibility, string, string][] = [
  ["private", "Only you", "Nobody else can find or use it."],
  ["restricted", "Invited people", "People you add below, once they sign in."],
  ["public", "Anyone with the link", "No account needed. Their questions count towards your usage limits."],
];

function Sharing({ agent }: { agent: Agent }) {
  const toast = useToast();
  const [visibility, setVisibility] = useState(agent.visibility);
  const [key, setKey] = useState("");
  const save = useAction((body: object) => api("PATCH", `/api/agents/${agent.id}/sharing`, body), [["agent", agent.id], ["agents"]]);
  const submit = (body: object, message: string) => save.mutate(body, { onSuccess: () => { setKey(""); toast(message); } });
  const link = agent.public_slug ? `${window.location.origin}/a/${agent.public_slug}` : null;
  return (
    <div className="narrow">
      {!agent.default_version_id && <Notice tone="warn">Others can only use this agent after you deploy a live version.</Notice>}
      <form onSubmit={(e) => { e.preventDefault(); submit({ visibility }, "Access updated"); }}>
        <fieldset className="choices">
          <legend>Who can use this agent</legend>
          {ACCESS.map(([value, title, text]) => (
            <label key={value} className="choice" htmlFor={`access-${value}`}>
              <input id={`access-${value}`} type="radio" name="visibility" value={value} checked={visibility === value} onChange={() => setVisibility(value)} />
              <span><strong>{title}</strong><span>{text}</span></span>
            </label>
          ))}
        </fieldset>
        {save.error && <Notice>{errorText(save.error)}</Notice>}
        <div className="actions actions-start"><Button type="submit" variant="primary" busy={save.isPending} disabled={visibility === agent.visibility}>Update access</Button></div>
      </form>
      {agent.visibility === "public" && link && (
        <>
          <section className="block"><h2>Public link</h2>
            <div className="inline"><input className="input" readOnly value={link} aria-label="Public link" onFocus={(e) => e.target.select()} /><CopyButton text={link} label="Copy link" /></div>
          </section>
          <section className="block"><h2>Access key</h2>
            <p className="muted">{agent.has_public_key ? "Visitors must enter a key. It can't be shown again, only replaced." : "Anyone who has the link can ask questions. Add a key to limit who can."}</p>
            <form className="inline" onSubmit={(e) => { e.preventDefault(); submit({ visibility: "public", public_key: key }, "Access key set"); }}>
              <input className="input" type="text" autoComplete="off" aria-label="New access key" placeholder="New access key" required minLength={8} maxLength={128} value={key} onChange={(e) => setKey(e.target.value)} />
              <Button type="submit" disabled={key.length < 8}>{agent.has_public_key ? "Replace key" : "Set key"}</Button>
              {agent.has_public_key && <Button variant="ghost" onClick={() => submit({ visibility: "public", public_key: "" }, "Access key removed")}>Remove</Button>}
            </form>
            <p className="field-hint">At least 8 characters.</p>
          </section>
        </>
      )}
      {agent.visibility !== "private" && <People agentId={agent.id} />}
    </div>
  );
}

function People({ agentId }: { agentId: string }) {
  const toast = useToast();
  const grants = useGrants(agentId);
  const [email, setEmail] = useState("");
  const invalidate = [["agent", agentId, "access"]];
  const add = useAction((e: string) => api("POST", `/api/agents/${agentId}/access`, { email: e }), invalidate);
  const remove = useAction((userId: string) => api("DELETE", `/api/agents/${agentId}/access/${userId}`), invalidate);
  return (
    <section className="block"><h2>People with access</h2>
      <form className="inline" onSubmit={(e) => { e.preventDefault(); add.mutate(email, { onSuccess: () => setEmail("") }); }}>
        <input className="input" type="email" required aria-label="Email of the person to add" placeholder="colleague@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
        <Button type="submit" busy={add.isPending}>Add person</Button>
      </form>
      {add.error && <Notice>{add.error instanceof ApiError && add.error.status === 404 ? "Nobody here uses that email. They need an account first." : errorText(add.error)}</Notice>}
      {grants.isPending ? <Skeleton lines={2} /> : grants.data?.length ? (
        <ul className="rows">{grants.data.map((g) => (
          <li key={g.user_id}><span>{g.email}</span><span className="muted">Added {formatDate(g.created_at)}</span>
            <IconButton label={`Remove ${g.email}`} onClick={() => remove.mutate(g.user_id, { onError: (e) => toast(errorText(e), "bad") })}><Trash2 /></IconButton></li>
        ))}</ul>
      ) : <p className="muted">Nobody added yet.</p>}
    </section>
  );
}

function Details({ agent }: { agent: Agent }) {
  const toast = useToast();
  const navigate = useNavigate();
  const [name, setName] = useState(agent.name);
  const [description, setDescription] = useState(agent.description ?? "");
  const save = useAction((body: object) => api("PATCH", `/api/agents/${agent.id}`, body), [["agent", agent.id], ["agents"]]);
  const remove = useAction(() => api("DELETE", `/api/agents/${agent.id}`), [["agents"], ["sessions"]]);
  return (
    <div className="narrow">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate({ name: name.trim(), description }, { onSuccess: () => toast("Details saved") }); }}>
        <TextField label="Name" required maxLength={150} value={name} onChange={(e) => setName(e.target.value)} />
        <TextArea label="Description" rows={3} maxLength={2000} hint="People see this before they start a chat." value={description} onChange={(e) => setDescription(e.target.value)} />
        {save.error && <Notice>{errorText(save.error)}</Notice>}
        <div className="actions actions-start"><Button type="submit" variant="primary" busy={save.isPending} disabled={!name.trim() || (name === agent.name && description === (agent.description ?? ""))}>Save details</Button></div>
      </form>
      <section className="block"><h2>Delete agent</h2>
        <p className="muted">Removes every version, its documents and all chats with it.</p>
        <Confirm trigger={<Button variant="danger" busy={remove.isPending}>Delete agent</Button>} title={`Delete ${agent.name}?`}
          body="All versions, documents and chats with this agent are removed for everyone. This can't be undone." action="Delete agent"
          onConfirm={() => remove.mutate(undefined, { onSuccess: () => navigate("/agents"), onError: (e) => toast(errorText(e), "bad") })} />
      </section>
    </div>
  );
}
