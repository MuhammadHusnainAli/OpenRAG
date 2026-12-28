import { useState } from "react";
import { useParams } from "react-router-dom";
import { usePublicAgent } from "../api/queries";
import { ChatView } from "../chat/ChatView";
import { Composer } from "../chat/Composer";
import { startTurn, stopTurn, clearTurn, useLiveTurn } from "../chat/live";
import type { Turn } from "../chat/Transcript";
import { Button, Empty, Skeleton, TextField } from "../ui";
import { AgentMark } from "../ui/Logo";
import { Suggestions } from "../chat/Suggestions";

export function PublicAgentPage() {
  const { slug = "" } = useParams();
  const agent = usePublicAgent(slug);
  const live = useLiveTurn(`public:${slug}`);
  const [turns, setTurns] = useState<Turn[]>([]); // nothing is stored for visitors
  const [key, setKey] = useState("");
  const [entered, setEntered] = useState(false);
  const [panel, setPanel] = useState(false);
  const turnKey = `public:${slug}`;

  if (agent.isPending) return <main className="page"><Skeleton /></main>;
  if (!agent.data) return <main className="center"><Empty title="This agent isn't available">The link may be wrong, or its owner stopped sharing it.</Empty></main>;
  if (!agent.data.is_live) return <main className="center"><Empty title={`${agent.data.name} isn't live yet`}>Ask its owner to publish it.</Empty></main>;
  if (agent.data.needs_key && !entered) {
    return (
      <main className="center">
        <form className="gate" onSubmit={(e) => { e.preventDefault(); setEntered(true); }}>
          <h1>{agent.data.name}</h1>
          <p className="muted">{agent.data.description}</p>
          <TextField label="Access key" type="password" required autoFocus value={key} onChange={(e) => setKey(e.target.value)} hint="The person who sent you the link has it." />
          <Button type="submit" variant="primary">Continue</Button>
        </form>
      </main>
    );
  }
  const ask = (question: string) => {
    clearTurn(turnKey);
    void startTurn({
      key: turnKey,
      path: `/api/agents/public/${encodeURIComponent(slug)}/chat`,
      question,
      body: { history: turns.slice(-20).map(({ role, content }) => ({ role, content: content.slice(0, 16000) })) },
      headers: key ? { "X-Agent-Key": key } : {},
      onEnd: (turn) => {
        if (turn.state !== "done" || !turn.text) return;
        setTurns((all) => [
          ...all,
          { id: crypto.randomUUID(), role: "user", content: turn.question, citations: null, steps: null },
          { id: crypto.randomUUID(), role: "assistant", content: turn.text, citations: turn.citations, steps: turn.steps },
        ]);
        queueMicrotask(() => clearTurn(turnKey));
      },
    });
  };
  return (
    <main className="public">
      <ChatView
        header={<header className="bar"><AgentMark /><h1 className="bar-title">{agent.data.name}</h1>
          {agent.data.needs_key && <Button size="sm" variant="ghost" onClick={() => setEntered(false)}>Change key</Button>}</header>}
        messages={turns}
        live={live?.state === "done" ? undefined : live}
        panelOpen={panel}
        onPanelChange={setPanel}
        onRetry={ask}
        intro={<><h2>{agent.data.name}</h2><p>{agent.data.description ?? "Ask a question about this agent's documents."}</p>
          <Suggestions questions={agent.data.starter_questions} onAsk={ask} /></>}
        composer={<Composer placeholder="Ask a question" streaming={live?.state === "streaming"} onSend={ask} onStop={() => stopTurn(turnKey)}
          note="This chat isn't saved. It ends when you close the page." />}
      />
    </main>
  );
}
