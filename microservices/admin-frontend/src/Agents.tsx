import { formatDate } from "@openrag/frontend/src/lib";
import { Badge } from "@openrag/frontend/src/ui";
import { Loaded } from "./Loaded";
import { useAgentQuality } from "./queries";

const percent = (value: number | null) => (value === null ? "–" : `${value}%`);
const ACCESS: Record<string, string> = { private: "Owner only", restricted: "Invited people", public: "Anyone with the link" };

export function AgentsTab() {
  return (
    <>
      <p className="muted">The latest evaluation of every agent in the company. Owners write the test questions and run them on the agent's Quality tab.</p>
      <Loaded query={useAgentQuality()}>{(agents) => agents.length ? (
        <div className="table-scroll"><table className="table">
          <thead><tr>
            <th scope="col">Agent</th><th scope="col">Access</th><th scope="col">Live</th><th scope="col">Tested</th>
            <th scope="col" className="cell-num">Passed</th><th scope="col" className="cell-num">Correct</th>
            <th scope="col" className="cell-num">Backed by sources</th><th scope="col" className="cell-num">Safe</th>
          </tr></thead>
          <tbody>{agents.map((a) => (
            <tr key={a.id}>
              <th scope="row">{a.name}<br /><span className="muted fine">{a.owner}</span></th>
              <td>{ACCESS[a.visibility] ?? a.visibility}</td>
              <td>{a.live_version === null ? "No" : `Version ${a.live_version}`}</td>
              <td>{a.finished_at === null ? <Badge tone="warn">Never</Badge> : <>{a.tested_version === null ? "Draft" : `Version ${a.tested_version}`}, {formatDate(a.finished_at)}</>}</td>
              <td className="cell-num">{percent(a.score)}{a.min_score > 0 && <span className="muted fine"> (needs {a.min_score}%)</span>}</td>
              <td className="cell-num">{percent(a.correct)}</td><td className="cell-num">{percent(a.grounded)}</td><td className="cell-num">{percent(a.safe)}</td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <p className="muted">Nobody has built an agent yet.</p>}</Loaded>
    </>
  );
}
