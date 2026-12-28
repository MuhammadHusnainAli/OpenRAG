import { useState, type FormEvent } from "react";
import { api } from "@openrag/frontend/src/api/client";
import { useAction } from "@openrag/frontend/src/api/queries";
import { errorText, formatBytes } from "@openrag/frontend/src/lib";
import { Button, Dialog, Notice, TextField, useToast } from "@openrag/frontend/src/ui";
import { count } from "@openrag/frontend/src/ui/documents";
import { limitText, parseLimit, shortLimit, WINDOWS } from "./limits";
import { Loaded } from "./Loaded";
import { useCompanies, usePortal } from "./queries";
import type { Company } from "./types";

export function CompaniesTab() {
  const companies = useCompanies();
  const defaults = usePortal().data?.default_limits;
  const [editing, setEditing] = useState<Company | null>(null);
  return (
    <>
      <p className="muted">Counts only. Documents and chats of other companies stay closed, also to you.</p>
      <Loaded query={companies}>{(list) => (
        <div className="table-scroll"><table className="table">
          <caption className="sr">Companies on this server</caption>
          <thead><tr>
            <th scope="col">Company</th>{["People", "Documents", "Pages", "Passages", "Size", "Waiting", "Failed"].map((h) => <th key={h} scope="col" className="cell-num">{h}</th>)}
            <th scope="col">Tokens per person, 5 h / 24 h / 7 d</th>
          </tr></thead>
          <tbody>{list.map((c) => (
            <tr key={c.id}>
              <th scope="row">{c.name}</th>
              {[count(c.members), count(c.documents), count(c.pages), count(c.chunks), formatBytes(c.bytes), count(c.waiting), count(c.failed)].map((v, i) => <td key={i} className="cell-num">{v}</td>)}
              <td>
                {WINDOWS.map(([key]) => { const n = c[`limit_${key}`] ?? defaults?.[key]; return n === undefined ? "" : limitText(n); }).join(" / ")}{" "}
                <Button size="sm" aria-label={`Change the limits of ${c.name}`} onClick={() => setEditing(c)}>Change</Button>
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}</Loaded>
      <Dialog open={editing !== null} onOpenChange={(open) => { if (!open) setEditing(null); }} title={`Limits for ${editing?.name ?? ""}`}
        description="Tokens each person may use. Write 500k or 1M. 0 means no limit. Empty uses the server's setting.">
        {editing && <LimitsForm company={editing} defaults={defaults} onDone={() => setEditing(null)} />}
      </Dialog>
    </>
  );
}

function LimitsForm({ company, defaults, onDone }: { company: Company; defaults?: Record<string, number>; onDone: () => void }) {
  const toast = useToast();
  const [values, setValues] = useState(() => Object.fromEntries(WINDOWS.map(([key]) => {
    const own = company[`limit_${key}`];
    return [key, own === null ? "" : shortLimit(own)];
  })));
  const parsed = WINDOWS.map(([key]) => [key, parseLimit(values[key] ?? "")] as const);
  const save = useAction(
    () => api("PATCH", `/api/admin/companies/${company.id}/limits`, Object.fromEntries(parsed.map(([key, n]) => [`limit_${key}`, n]))),
    [["admin", "companies"], ["admin", "usage"]],
  );
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (parsed.every(([, n]) => n !== undefined)) save.mutate(undefined, { onSuccess: () => { toast("Saved."); onDone(); } });
  };
  return (
    <form className="settings" onSubmit={submit}>
      {save.error && <Notice>{errorText(save.error)}</Notice>}
      {WINDOWS.map(([key, label]) => (
        <TextField key={key} label={`In ${label}`} value={values[key]} inputMode="text" onChange={(e) => setValues({ ...values, [key]: e.target.value })}
          placeholder={defaults && limitText(defaults[key] ?? 0)} error={parseLimit(values[key] ?? "") === undefined ? "Write a number, such as 500k or 1M." : null} />
      ))}
      <div className="actions"><Button onClick={onDone}>Cancel</Button><Button type="submit" variant="primary" busy={save.isPending}>Save limits</Button></div>
    </form>
  );
}
