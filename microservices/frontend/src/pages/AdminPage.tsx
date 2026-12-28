import { useDeferredValue, useState, type ReactNode } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import {
  useAction, useCompanies, useCompanySettings, useDocStats, useFeedback, useGuardrails, useInvites,
  useMe, useMembers, useOverview,
} from "../api/queries";
import type { CompanySettings, FeedbackItem, Invite, Member, Role } from "../api/types";
import { errorText, formatBytes, formatDate, formatTime } from "../lib";
import {
  Badge, Button, Confirm, CopyButton, LoadError, Notice, Select, Skeleton, TabPanel, Tabs, TextArea,
  TextField, useToast,
} from "../ui";
import { count, FilterBar, NO_FILTER, STATUS, TotalsTable } from "../ui/documents";
import { MenuButton } from "./Shell";

export function AdminPage() {
  const me = useMe().data;
  const [params, setParams] = useSearchParams();
  if (!me) return null;
  const tabs: { value: string; label: string; panel: ReactNode }[] = [
    ...(me.role === "admin" ? [
      { value: "overview", label: "Overview", panel: <OverviewTab /> },
      { value: "people", label: "People", panel: <PeopleTab /> },
      { value: "feedback", label: "Feedback", panel: <FeedbackTab /> },
      { value: "guardrails", label: "Guardrails", panel: <GuardrailsTab /> },
      { value: "settings", label: "Settings", panel: <SettingsTab /> },
    ] : []),
    ...(me.is_superuser ? [{ value: "companies", label: "All companies", panel: <CompaniesTab /> }] : []),
  ];
  const first = tabs[0];
  if (!first) return <Navigate to="/" replace />;
  const current = tabs.find((t) => t.value === params.get("tab"))?.value ?? first.value;
  return (
    <div className="admin">
      <header className="bar"><MenuButton /><h1 className="bar-title">{me.role === "admin" ? me.company : "Server"}</h1></header>
      <Tabs label="Administration" value={current} onChange={(tab) => setParams({ tab }, { replace: true })} tabs={tabs}>
        {tabs.map((t) => <TabPanel key={t.value} value={t.value}><div className="page">{t.panel}</div></TabPanel>)}
      </Tabs>
    </div>
  );
}

/** Loading, failure and data of one query, so every tab treats them the same. */
function Loaded<T>({ query, children }: {
  query: { data?: T; error: Error | null; refetch: () => unknown }; children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return children(query.data);
  if (query.error) return <LoadError error={errorText(query.error)} retry={() => void query.refetch()} />;
  return <Skeleton lines={5} />;
}
const Stat = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="stat"><dt>{label}</dt><dd>{children}</dd></div>
);

const monthName = (group: string) =>
  new Date(`${group}-01T00:00:00Z`).toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" });
const typeName = (group: string) => (group === "other" ? "Other" : group.toUpperCase());
const statusName = (group: string) => STATUS[group] ?? group;

function OverviewTab() {
  const overview = useOverview();
  return (
    <Loaded query={overview}>{(o) => {
      const all = [o.library, o.chats, o.agents];
      const sum = (key: "documents" | "pages" | "passages" | "size_bytes") => all.reduce((n, t) => n + t[key], 0);
      const rated = o.helpful_30d + o.not_helpful_30d;
      return (
        <>
          <dl className="stats">
            <Stat label="Documents">{count(sum("documents"))}</Stat>
            <Stat label="Pages">{count(sum("pages"))}</Stat>
            <Stat label="Passages">{count(sum("passages"))}</Stat>
            <Stat label="Stored files">{formatBytes(sum("size_bytes"))}</Stat>
            <Stat label="People">{count(o.members)}</Stat>
            <Stat label="Questions, 30 days">{count(o.questions_30d)}</Stat>
            <Stat label="Rated helpful, 30 days">{rated ? `${count(o.helpful_30d)} of ${count(rated)}` : "No ratings"}</Stat>
            <Stat label="Guardrail events, 30 days">{count(o.guardrails_30d)}</Stat>
          </dl>
          <section className="block"><h2>Where they are</h2>
            <TotalsTable caption="Documents by place" groupLabel="Place" rows={[
              { ...o.library, group: "Library" }, { ...o.chats, group: "Private chats" }, { ...o.agents, group: "Agents" },
            ]} />
          </section>
          <CountTool />
          {o.by_type.length > 0 && (
            <>
              <section className="block"><h2>By month added</h2>
                <p className="muted">Library and chats, without agents.</p>
                <TotalsTable caption="Documents by month" groupLabel="Month" rows={o.by_month} label={monthName} /></section>
              <section className="block"><h2>By type</h2><TotalsTable caption="Documents by type" groupLabel="Type" rows={o.by_type} label={typeName} /></section>
              <section className="block"><h2>By state</h2><TotalsTable caption="Documents by state" groupLabel="State" rows={o.by_status} label={statusName} /></section>
            </>
          )}
        </>
      );
    }}</Loaded>
  );
}

const GROUPS: Record<string, [label: string, name?: (group: string) => string]> = {
  uploader: ["Person"], month: ["Month", monthName], file_type: ["Type", typeName], status: ["State", statusName],
};

/** "How many PDFs were added in December?" without asking the AI. */
function CountTool() {
  const [filter, setFilter] = useState(NO_FILTER);
  const [group, setGroup] = useState("uploader");
  const wanted = useDeferredValue(filter);
  const total = useDocStats(wanted, "");
  const rows = useDocStats(wanted, group);
  const [label, name] = GROUPS[group] ?? ["Group"];
  return (
    <section className="block"><h2>Count documents</h2>
      <p className="muted">Everything added to the library or to a chat. Days are in UTC.</p>
      <FilterBar value={filter} onChange={setFilter} />
      <Loaded query={total}>{([t]) => t && (
        <p className="count" role="status">
          <strong>{count(t.documents)}</strong> {t.documents === 1 ? "document" : "documents"}, <strong>{count(t.pages)}</strong> {t.pages === 1 ? "page" : "pages"}
          {t.without_pages > 0 && <span className="muted"> ({count(t.without_pages)} without a page count)</span>}
        </p>
      )}</Loaded>
      <div className="narrow-field">
        <Select label="Break down by" value={group} onChange={(e) => setGroup(e.target.value)}>
          {Object.entries(GROUPS).map(([key, [text]]) => <option key={key} value={key}>{text}</option>)}
        </Select>
      </div>
      <Loaded query={rows}>{(r) => r.length > 0 && <TotalsTable caption={`Matching documents by ${label.toLowerCase()}`} groupLabel={label} rows={r} label={name} />}</Loaded>
    </section>
  );
}

const ROLES: Record<Role, string> = { member: "Member", admin: "Admin" };
const roleOptions = Object.entries(ROLES).map(([key, label]) => <option key={key} value={key}>{label}</option>);

function PeopleTab() {
  const toast = useToast();
  const members = useMembers();
  const invites = useInvites();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const invite = useAction(() => api<Invite & { link: string }>("POST", "/api/admin/invites", { email: email.trim(), role }), [["admin", "invites"]]);
  const revoke = useAction((id: string) => api("DELETE", `/api/admin/invites/${id}`), [["admin", "invites"]]);
  return (
    <>
      <section><h2>Invite someone</h2>
        <form className="inline inline-fields" onSubmit={(e) => { e.preventDefault(); invite.mutate(undefined, { onSuccess: () => setEmail("") }); }}>
          <TextField label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Select label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>{roleOptions}</Select>
          <Button type="submit" variant="primary" busy={invite.isPending}>Create invitation</Button>
        </form>
        {invite.error && <Notice>{errorText(invite.error)}</Notice>}
        {invite.data && (
          <Notice tone="good" action={<CopyButton text={invite.data.link} label="Copy link" />}>
            Only {invite.data.email} can use this link, once. It won't be shown again.<code className="secret">{invite.data.link}</code>
          </Notice>
        )}
        {!!invites.data?.length && (
          <ul className="rows">{invites.data.map((i) => (
            <li key={i.id}>
              <span>{i.email}</span><span className="muted">{ROLES[i.role]}, expires {formatDate(i.expires_at)}</span>
              <Button size="sm" onClick={() => revoke.mutate(i.id, { onError: (e) => toast(errorText(e), "bad") })}>Withdraw</Button>
            </li>
          ))}</ul>
        )}
      </section>
      <section className="block"><h2>People</h2>
        <Loaded query={members}>{(list) => <ul className="rows">{list.map((m) => <MemberRow key={m.id} member={m} />)}</ul>}</Loaded>
      </section>
    </>
  );
}

function MemberRow({ member }: { member: Member }) {
  const me = useMe().data;
  const toast = useToast();
  const update = useAction((body: Partial<Member>) => api("PATCH", `/api/admin/members/${member.id}`, body), [["admin", "members"], ["me"]]);
  const change = (body: Partial<Member>) => update.mutate(body, { onError: (e) => toast(errorText(e), "bad") });
  const name = member.display_name || member.email;
  return (
    <li>
      <span>{name}{member.display_name && <span className="muted"> {member.email}</span>}</span>
      <span className="muted">{member.last_login_at ? `Last signed in ${formatDate(member.last_login_at)}` : "Never signed in"}</span>
      {!member.is_active && <Badge>Blocked</Badge>}
      <select className="input input-sm" aria-label={`Role of ${name}`} value={member.role} disabled={update.isPending} onChange={(e) => change({ role: e.target.value as Role })}>{roleOptions}</select>
      {member.id !== me?.id && (member.is_active ? (
        <Confirm trigger={<Button size="sm">Block</Button>} title={`Block ${name}?`} action="Block"
          body="They are signed out and their API keys stop working. Their documents stay." onConfirm={() => change({ is_active: false })} />
      ) : <Button size="sm" onClick={() => change({ is_active: true })}>Unblock</Button>)}
    </li>
  );
}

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

function FeedbackTab() {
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
};

function GuardrailsTab() {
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

const SWITCHES: [key: "block_prompt_attacks" | "check_answers" | "mask_personal_data", title: string, text: string][] = [
  ["block_prompt_attacks", "Refuse questions that try to override the rules", "Such as “ignore your instructions”. Every refusal is listed under Guardrails."],
  ["check_answers", "Check answers against their sources", "A second, short AI call per answer. Readers see a note when the passages don't back it."],
  ["mask_personal_data", "Hide personal data from the AI", "Replaces email addresses, phone, card and ID numbers in passages with placeholders. Answers can't contain them either."],
];

function SettingsTab() {
  const toast = useToast();
  const settings = useCompanySettings();
  const save = useAction((body: Partial<CompanySettings>) => api("PATCH", "/api/admin/settings", body), [["admin", "settings"], ["me"]]);
  const change = (body: Partial<CompanySettings>) => save.mutate(body, { onError: (e) => toast(errorText(e), "bad"), onSuccess: () => toast("Saved.") });
  return (
    <Loaded query={settings}>{(s) => (
      <div className="settings">
        <form key={s.name} className="inline inline-fields" onSubmit={(e) => { e.preventDefault(); change({ name: String(new FormData(e.currentTarget).get("name")).trim() }); }}>
          <TextField label="Company name" name="name" required maxLength={150} defaultValue={s.name} />
          <Button type="submit" busy={save.isPending}>Rename</Button>
        </form>
        <fieldset className="choices"><legend>Guardrails</legend>
          {SWITCHES.map(([key, title, text]) => (
            <label key={key} className="choice">
              <input type="checkbox" checked={s[key]} disabled={save.isPending} onChange={(e) => change({ [key]: e.target.checked })} />
              <span>{title}<span>{text}</span></span>
            </label>
          ))}
        </fieldset>
      </div>
    )}</Loaded>
  );
}

function CompaniesTab() {
  const companies = useCompanies();
  return (
    <>
      <p className="muted">Counts only. Documents and chats of other companies stay closed, also to you.</p>
      <Loaded query={companies}>{(list) => (
        <div className="table-scroll"><table className="table">
          <thead><tr>
            <th scope="col">Company</th>{["People", "Documents", "Pages", "Passages", "Size", "Waiting", "Failed"].map((h) => <th key={h} scope="col" className="cell-num">{h}</th>)}
          </tr></thead>
          <tbody>{list.map((c) => (
            <tr key={c.id}>
              <th scope="row">{c.name}</th>
              {[count(c.members), count(c.documents), count(c.pages), count(c.chunks), formatBytes(c.bytes), count(c.waiting), count(c.failed)].map((v, i) => <td key={i} className="cell-num">{v}</td>)}
            </tr>
          ))}</tbody>
        </table></div>
      )}</Loaded>
    </>
  );
}
