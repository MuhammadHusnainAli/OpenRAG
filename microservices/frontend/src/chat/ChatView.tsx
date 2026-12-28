import { X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import type { Citation } from "../api/types";
import { cx } from "../lib";
import { IconButton, TabPanel, Tabs } from "../ui";
import { Evidence } from "./Evidence";
import type { LiveTurn } from "./live";
import { LIVE_ID, Transcript, type Selection, type Turn } from "./Transcript";

/** Conversation on the left, what it rests on at the right. On narrow screens the side
 *  panel becomes a sheet over the conversation. */
export function ChatView({
  header, messages, live, intro, composer, fileUrl, documents, panelOpen, onPanelChange, onRetry,
}: {
  header: ReactNode;
  messages: Turn[];
  live?: LiveTurn;
  intro: ReactNode;
  composer: ReactNode;
  fileUrl?: (documentId: string) => string;
  documents?: ReactNode;
  panelOpen: boolean;
  onPanelChange: (open: boolean) => void;
  onRetry?: (question: string) => void;
}) {
  const [picked, setPicked] = useState<Selection | null>(null);
  const [tab, setTab] = useState<"documents" | "evidence">(documents ? "documents" : "evidence");

  const liveCitations = live?.citations;
  const citationsOf = (id: string): Citation[] =>
    (id === LIVE_ID ? liveCitations : messages.find((m) => m.id === id)?.citations) ?? [];
  // default to the newest answer that cites something
  const latest = liveCitations?.length ? LIVE_ID : messages.findLast((m) => m.citations?.length)?.id;
  const selection = picked && citationsOf(picked.messageId).length ? picked : null;
  const shown = selection?.messageId ?? latest;
  const citations = shown ? citationsOf(shown) : [];

  const select = (next: Selection) => {
    setPicked(next);
    setTab("evidence");
    onPanelChange(true);
  };
  const empty = !messages.length && !live;
  useEffect(() => {
    if (!panelOpen) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") onPanelChange(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [panelOpen, onPanelChange]);

  const evidence = citations.length ? (
    <Evidence
      citations={citations}
      active={selection?.n}
      fileUrl={fileUrl}
      onSelect={(n) => shown && setPicked({ messageId: shown, n })}
    />
  ) : (
    <p className="panel-empty">
      When an answer cites a document, the exact passages appear here so you can check them.
    </p>
  );

  return (
    <div className={cx("chat", panelOpen && "chat-panel-open")}>
      <section className="chat-main">
        {header}
        {empty ? (
          <div className="home"><div className="intro">{intro}</div>{composer}</div>
        ) : (
          <>
            <Transcript messages={messages} live={live} selection={selection} onSelect={select} onRetry={onRetry} />
            {composer}
          </>
        )}
      </section>
      <aside className={cx("panel", panelOpen && "panel-open")} aria-label="Documents and sources">
        <IconButton label="Close panel" className="panel-close" onClick={() => onPanelChange(false)}><X /></IconButton>
        {documents ? (
          <Tabs
            label="Panel" value={tab} onChange={(v) => setTab(v as typeof tab)}
            tabs={[
              { value: "documents", label: "Documents" },
              { value: "evidence", label: citations.length ? `Sources (${citations.length})` : "Sources" },
            ]}
          >
            <TabPanel value="documents">{documents}</TabPanel>
            <TabPanel value="evidence">{evidence}</TabPanel>
          </Tabs>
        ) : (
          <><h2 className="panel-title">Sources</h2>{evidence}</>
        )}
      </aside>
    </div>
  );
}
