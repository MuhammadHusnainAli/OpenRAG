import { ArrowDown, RotateCcw } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Citation, Grounding, Rating, Step } from "../api/types";
import { Button, CopyButton, Notice } from "../ui";
import { Answer } from "./Answer";
import { Feedback, GroundingNote } from "./Feedback";
import type { LiveTurn } from "./live";
import { Steps } from "./Steps";

export interface Turn {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[] | null;
  steps: Step[] | null;
  complete?: boolean;
  grounding?: Grounding | null;
  /** Undefined when the reader can't rate it, e.g. behind a public link. */
  feedback?: Rating | null;
}
/** Which passage is open: citation numbers restart per answer, so both parts matter. */
export interface Selection { messageId: string; n: number }
export const LIVE_ID = "live";

export function Transcript({ messages, live, selection, onSelect, onRetry }: {
  messages: Turn[];
  live?: LiveTurn;
  selection: Selection | null;
  onSelect: (selection: Selection) => void;
  onRetry?: (question: string) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const [pinned, setPinned] = useState(true);

  const toEnd = (behavior: ScrollBehavior = "auto") => {
    const el = scroller.current;
    el?.scrollTo({ top: el.scrollHeight, behavior });
  };
  useLayoutEffect(() => {
    if (pinned) toEnd();
  }, [messages, live, pinned]);
  useEffect(() => {
    if (live?.state === "streaming" && !live.text && !live.steps.length) setPinned(true);
  }, [live]);

  const row = (t: Turn) =>
    t.role === "user" ? (
      <article key={t.id} className="turn-user" aria-label="You"><p>{t.content}</p></article>
    ) : (
      <article key={t.id} className="turn-answer" aria-label="Answer">
        <Steps steps={t.steps ?? []} />
        <Answer
          text={t.content}
          citations={t.citations ?? []}
          active={selection?.messageId === t.id ? selection.n : undefined}
          onCite={(n) => onSelect({ messageId: t.id, n })}
        />
        {t.complete === false && <p className="muted">This answer was interrupted and may be missing something.</p>}
        <GroundingNote grounding={t.grounding} />
        <div className="turn-actions">
          <CopyButton text={t.content} label="Copy answer" />
          {t.feedback !== undefined && <Feedback messageId={t.id} value={t.feedback} />}
        </div>
      </article>
    );

  return (
    <div className="transcript-wrap">
      <div
        ref={scroller}
        className="transcript"
        onScroll={(e) => {
          const el = e.currentTarget;
          setPinned(el.scrollHeight - el.scrollTop - el.clientHeight < 60);
        }}
      >
        <div className="transcript-inner">
          {messages.map(row)}
          {live && (
            <>
              {row({ id: "question", role: "user", content: live.question, citations: null, steps: null })}
              {live.state === "done" ? (
                row({ id: LIVE_ID, role: "assistant", content: live.text, citations: live.citations, steps: live.steps, grounding: live.grounding })
              ) : (
                <article className="turn-answer" aria-label="Answer" aria-busy={live.state === "streaming"}>
                  <Steps steps={live.steps} live={live.state === "streaming" && !live.text} />
                  {live.text && (
                    <Answer
                      text={live.text} citations={live.citations}
                      active={selection?.messageId === LIVE_ID ? selection.n : undefined}
                      onCite={(n) => onSelect({ messageId: LIVE_ID, n })}
                    />
                  )}
                  {live.checking && live.state === "streaming" && (
                    <p className="thinking" role="status">Checking the answer against its sources</p>
                  )}
                  {live.state === "streaming" && !live.text && !live.steps.some((s) => s.status === "running") && (
                    <p className="thinking" role="status">{live.steps.length ? "Weighing the evidence" : "Working out what to look for"}</p>
                  )}
                  {live.state === "stopped" && !live.checking && <p className="muted">You stopped this answer.</p>}
                  {live.state === "error" && (
                    <Notice action={onRetry && (
                      <Button size="sm" onClick={() => onRetry(live.question)}><RotateCcw aria-hidden />Ask again</Button>
                    )}>
                      {live.error}
                    </Notice>
                  )}
                </article>
              )}
            </>
          )}
        </div>
      </div>
      {!pinned && (
        <Button size="sm" className="to-end" onClick={() => toEnd("smooth")}>
          <ArrowDown aria-hidden />Latest
        </Button>
      )}
    </div>
  );
}
