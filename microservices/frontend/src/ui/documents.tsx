import { useConfig } from "../api/queries";
import type { DocFilter, Totals } from "../api/types";
import { formatBytes } from "../lib";
import { Select, TextField } from ".";

export const NO_FILTER: DocFilter = {
  name: "", file_type: "", uploaded_from: "", uploaded_to: "", status: "", mine: false,
};
export const STATUS: Record<string, string> = {
  pending: "Waiting", processing: "Being read", ready: "Ready", failed: "Couldn't be read",
};
export const count = (n: number) => n.toLocaleString();

export function FilterBar({ value, onChange }: { value: DocFilter; onChange: (f: DocFilter) => void }) {
  const types = (useConfig().data?.upload_extensions ?? []).map((e) => e.slice(1)).filter((e) => e !== "htm");
  const set = (part: Partial<DocFilter>) => onChange({ ...value, ...part });
  return (
    <div className="filters" role="search" aria-label="Filter documents">
      <TextField label="Name" type="search" maxLength={200} value={value.name} onChange={(e) => set({ name: e.target.value })} />
      <Select label="Type" value={value.file_type} onChange={(e) => set({ file_type: e.target.value })}>
        <option value="">Any</option>
        {types.map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}
      </Select>
      <TextField label="Added from" type="date" max={value.uploaded_to || undefined} value={value.uploaded_from} onChange={(e) => set({ uploaded_from: e.target.value })} />
      <TextField label="Added until" type="date" min={value.uploaded_from || undefined} value={value.uploaded_to} onChange={(e) => set({ uploaded_to: e.target.value })} />
      <Select label="State" value={value.status} onChange={(e) => set({ status: e.target.value })}>
        <option value="">Any</option>
        {Object.entries(STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </Select>
      <label className="check"><input type="checkbox" checked={value.mine} onChange={(e) => set({ mine: e.target.checked })} />Added by me</label>
    </div>
  );
}

/** One measure per group: the bar shows documents, the columns hold every exact number. */
export function TotalsTable({ caption, groupLabel, rows, label = (g) => g }: {
  caption: string; groupLabel: string; rows: Totals[]; label?: (group: string) => string;
}) {
  const most = Math.max(1, ...rows.map((r) => r.documents));
  return (
    <div className="table-scroll">
      <table className="table totals">
        <caption className="sr">{caption}</caption>
        <thead><tr>
          <th scope="col">{groupLabel}</th><th scope="col" className="cell-bar cell-num">Documents</th>
          <th scope="col" className="cell-num">Pages</th><th scope="col" className="cell-num">Passages</th>
          <th scope="col" className="cell-num">Size</th>
        </tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.group}>
              <th scope="row">{label(r.group ?? "All")}</th>
              <td className="cell-bar"><div>
                <span className="bar-track" aria-hidden>
                  {r.documents > 0 && <span className="bar-mark" style={{ width: `${(r.documents / most) * 100}%` }} />}
                </span>
                <span className="num">{count(r.documents)}</span>
              </div></td>
              <td className="cell-num">{count(r.pages)}</td>
              <td className="cell-num">{count(r.passages)}</td>
              <td className="cell-num">{formatBytes(r.size_bytes)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
