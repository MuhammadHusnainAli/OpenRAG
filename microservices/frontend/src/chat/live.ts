import { useSyncExternalStore } from "react";
import { streamChat } from "../api/client";
import type { Citation, Grounding, Step } from "../api/types";
import { errorText } from "../lib";

/** A turn in progress. Kept outside React so an answer keeps streaming while the user
 *  navigates away, and survives the URL change when a new conversation gets its id. */
export interface LiveTurn {
  question: string;
  text: string;
  steps: Step[];
  citations: Citation[];
  /** The text is complete and its claims are being checked. */
  checking?: boolean;
  grounding?: Grounding | null;
  state: "streaming" | "done" | "error" | "stopped";
  error?: string;
}

interface StartOptions {
  key: string;
  path: string;
  question: string;
  body?: Record<string, unknown>;
  headers?: Record<string, string>;
  /** Runs when the turn ended for any reason, before listeners see the final state. */
  onEnd?: (turn: LiveTurn, conversationId?: string) => void;
}

const turns = new Map<string, LiveTurn>();
const aborts = new Map<string, AbortController>();
const listeners = new Set<() => void>();

function set(key: string, turn: LiveTurn | null) {
  if (turn) turns.set(key, turn);
  else turns.delete(key);
  listeners.forEach((notify) => notify());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
};
export const useLiveTurn = (key: string) => useSyncExternalStore(subscribe, () => turns.get(key));
export const clearTurn = (key: string) => {
  if (turns.get(key)?.state !== "streaming") set(key, null);
};
export const stopTurn = (key: string) => aborts.get(key)?.abort();
export function resetTurns() {
  aborts.forEach((a) => a.abort());
  turns.clear();
}

export async function startTurn({ key, path, question, body, headers, onEnd }: StartOptions) {
  if (turns.get(key)?.state === "streaming") return;
  const abort = new AbortController();
  aborts.set(key, abort);
  let turn: LiveTurn = { question, text: "", steps: [], citations: [], state: "streaming" };
  let conversationId: string | undefined;
  set(key, turn);

  // tokens can arrive faster than frames; publish at most once per frame
  let frame = 0;
  const publish = () => {
    frame ||= requestAnimationFrame(() => {
      frame = 0;
      if (turn.state === "streaming") set(key, turn);
    });
  };

  try {
    for await (const ev of streamChat(path, { message: question, ...body }, abort.signal, headers)) {
      if ("token" in ev) turn = { ...turn, text: turn.text + ev.token };
      else if ("step" in ev) {
        const known = turn.steps.some((s) => s.id === ev.step.id);
        turn = {
          ...turn,
          steps: known
            ? turn.steps.map((s) => (s.id === ev.step.id ? ev.step : s))
            : [...turn.steps, ev.step],
        };
      } else if ("error" in ev) turn = { ...turn, state: "error", error: ev.error };
      else if ("done" in ev) {
        conversationId = ev.conversation_id;
        turn = {
          ...turn, state: "done", checking: false, citations: ev.citations, grounding: ev.grounding,
        };
      } else turn = { ...turn, checking: true, citations: ev.citations };
      publish();
    }
    if (turn.state === "streaming") {
      turn = { ...turn, state: "error", error: "The connection closed before the answer was finished." };
    }
  } catch (e) {
    turn = abort.signal.aborted
      ? { ...turn, state: "stopped" }
      : { ...turn, state: "error", error: errorText(e) };
  }
  cancelAnimationFrame(frame);
  aborts.delete(key);
  onEnd?.(turn, conversationId);
  set(key, turn);
}
