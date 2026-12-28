import { count } from "@openrag/frontend/src/ui/documents";
import { limitText, WINDOWS } from "./limits";
import { Loaded } from "./Loaded";
import { useUsageReport } from "./queries";

export function UsageTab() {
  const report = useUsageReport();
  return (
    <>
      <p className="muted page-intro">Tokens per person, counted back from now. Questions to someone's public agents count towards that person. The server's operator sets the limits.</p>
      <Loaded query={report}>{(r) => (
        <div className="table-scroll"><table className="table">
          <caption className="sr">Tokens used per person</caption>
          <thead><tr><th scope="col">Person</th>{WINDOWS.map(([key, label]) => <th key={key} scope="col" className="cell-num">{label}</th>)}</tr></thead>
          <tbody>
            <tr><th scope="row" className="muted">Limit per person</th>{WINDOWS.map(([key]) => <td key={key} className="cell-num muted">{limitText(r.limits[key])}</td>)}</tr>
            {r.members.map((m) => (
              <tr key={m.id}>
                <th scope="row">{m.email}</th>
                {WINDOWS.map(([key]) => {
                  const full = r.limits[key] > 0 && m[`used_${key}`] >= r.limits[key];
                  return <td key={key} className="cell-num">{count(m[`used_${key}`])}{full && <span className="text-bad"> Limit reached</span>}</td>;
                })}
              </tr>
            ))}
          </tbody>
        </table></div>
      )}</Loaded>
    </>
  );
}
