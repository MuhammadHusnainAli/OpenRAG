import { PanelRight } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { queryClient, useAgent, useAgents, useMe, useSession } from "../api/queries";
import type { Agent } from "../api/types";
import { ChatView } from "../chat/ChatView";
import { Composer } from "../chat/Composer";
import { clearTurn, startTurn, stopTurn, useLiveTurn } from "../chat/live";
import { errorText } from "../lib";
import { withoutLiveTurn } from "../messages";
import { IconButton, LoadError, Skeleton } from "../ui";
import { AgentAvatar } from "../ui/Logo";
import { Suggestions } from "../chat/Suggestions";
import { BackButton } from "./Shell";

export function AgentChatPage() {
  const { id = "", conversationId } = useParams();
  const shared = useAgents("shared");
  const own = useAgent(id); // 404 for people it is shared with
  const sharedAgent = shared.data?.find((a) => a.id === id);
  const agent = own.data ?? sharedAgent;
  if (!agent && (own.isPending || shared.isPending)) return <div className="page"><Skeleton /></div>;
  return (
    <AgentChat
      key={conversationId ?? "new"} agentId={id} agent={agent} owned={!!own.data} conversationId={conversationId}
      header={<><BackButton /><AgentAvatar name={agent?.name ?? "Agent"} /><h1 className="bar-title">{agent?.name ?? "Agent"}</h1><span className="grow" />{own.data && <Link className="btn btn-ghost btn-sm" to={`/agents/${id}`}>Edit agent</Link>}</>}
    />
  );
}

/** Also used by the builder, where ``versionId`` picks what is being tested. */
export function AgentChat({ agentId, agent, owned, conversationId, versionId, header }: {
  agentId: string;
  agent?: Agent;
  owned: boolean;
  conversationId?: string;
  versionId?: string;
  header: React.ReactNode;
}) {
  const navigate = useNavigate();
  const me = useMe().data;
  const testing = versionId !== undefined;
  const [testConversation, setTestConversation] = useState<string>();
  const cid = testing ? testConversation : conversationId;
  const session = useSession(cid);
  const key = testing ? `test:${versionId}` : `agent:${agentId}:${cid ?? "new"}`;
  const live = useLiveTurn(key);
  const [panel, setPanel] = useState(false);

  const ask = (question: string) => {
    clearTurn(key);
    void startTurn({
      key,
      path: `/api/agents/${agentId}/chat`,
      question,
      body: { conversation_id: cid, version_id: versionId },
      onEnd: (turn, newId) => {
        void queryClient.invalidateQueries({ queryKey: ["sessions"] });
        if (turn.state !== "done" || !newId) return;
        void queryClient.invalidateQueries({ queryKey: ["session", newId] }).then(() => {
          if (testing) setTestConversation(newId);
          else if (!cid) navigate(`/agents/${agentId}/chat/${newId}`, { replace: true });
          else clearTurn(key);
        });
      },
    });
  };
  // once the new test conversation has loaded, the stored messages take over
  const stored = session.data?.messages ?? [];
  const showLive = live && !(live.state === "done" && stored.at(-1)?.role === "assistant" && stored.at(-1)?.content === live.text);

  if (session.error) return <div className="page"><LoadError error={errorText(session.error)} retry={() => session.refetch()} /></div>;
  return (
    <ChatView
      header={<header className="bar">{header}<IconButton label="Show sources" className="panel-toggle" onClick={() => setPanel(true)}><PanelRight /></IconButton></header>}
      messages={showLive ? withoutLiveTurn(stored, live.question) : stored}
      live={showLive ? live : undefined}
      fileUrl={owned ? (doc) => `/api/agents/${agentId}/knowledge/${doc}/file` : undefined}
      panelOpen={panel}
      onPanelChange={setPanel}
      onRetry={ask}
      intro={cid && session.isPending ? <Skeleton lines={4} /> : (
        <><h2>{testing ? "Try the draft" : agent?.name ?? "Ask this agent"}</h2>
          <p>{testing ? "Ask what your users would ask. Changes you save apply to the next question." : agent?.description ?? `Hi${me?.display_name ? ` ${me.display_name.split(" ")[0]}` : ""}. Ask a question about this agent's documents.`}</p>
          <Suggestions questions={agent?.starter_questions} onAsk={ask} /></>
      )}
      composer={
        <Composer placeholder={testing ? "Ask the draft something" : "Ask a question"} streaming={live?.state === "streaming"}
          onSend={ask} onStop={() => stopTurn(key)} />
      }
    />
  );
}
