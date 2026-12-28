import { useDeferredValue, useState, type ReactNode } from "react";
import { formatBytes } from "@openrag/frontend/src/lib";
import { Select } from "@openrag/frontend/src/ui";
import { count, FilterBar, NO_FILTER, STATUS, TotalsTable } from "@openrag/frontend/src/ui/documents";
import { Loaded } from "./Loaded";
import { useDocStats, useOverview } from "./queries";

const Stat = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="stat"><dt>{label}</dt><dd>{children}</dd></div>
);

const monthName = (group: string) =>
  new Date(`${group}-01T00:00:00Z`).toLocaleDateString(undefined, { month: "short", year: "numeric", timeZone: "UTC" });
const typeName = (group: string) => (group === "other" ? "Other" : group.toUpperCase());
const statusName = (group: string) => STATUS[group] ?? group;

export function OverviewTab() {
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
            <Stat label="Rated helpful, 30 days">{rated ? `${count(o.helpful_30d)} of ${count(rated)}` : <span className="stat-none">No ratings</span>}</Stat>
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
