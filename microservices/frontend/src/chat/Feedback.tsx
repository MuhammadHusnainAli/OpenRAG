import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import { useAction } from "../api/queries";
import type { Grounding, Rating } from "../api/types";
import { errorText } from "../lib";
import { Button, IconButton, Notice, TextField, useToast } from "../ui";

const GROUNDING: Record<Grounding["status"], string> = {
  supported: "Checked: the cited passages back this answer.",
  partial: "The cited passages don't back everything here.",
  unsupported: "The cited passages don't back this answer. Read them before you rely on it.",
  uncited: "This answer doesn't cite a passage, so there is nothing to check it against.",
  withheld: "An answer was held back, because the documents don't back it.",
  unchecked: "This answer couldn't be checked against its sources.",
};

export function GroundingNote({ grounding }: { grounding?: Grounding | null }) {
  if (!grounding) return null;
  const text = GROUNDING[grounding.status];
  if (grounding.status === "supported" || grounding.status === "unchecked") {
    return <p className="muted fine">{text}</p>;
  }
  return <Notice tone="warn">{text}{grounding.note && ` ${grounding.note}`}</Notice>;
}

/** Rating an answer shows it to the company's admins, so it says so before the click. */
export function Feedback({ messageId, value }: { messageId: string; value: Rating | null }) {
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [comment, setComment] = useState("");
  const path = `/api/messages/${messageId}/feedback`;
  const save = useAction(
    (rating: Rating) => api("PUT", path, rating),
    [["session"]],
  );
  const clear = useAction(() => api("DELETE", path), [["session"]]);
  const onError = (e: unknown) => toast(errorText(e), "bad");
  const press = (rating: 1 | -1) => {
    if (value?.rating === rating) {
      setAsking(false);
      return clear.mutate(undefined, { onError });
    }
    save.mutate({ rating, comment: null }, { onError, onSuccess: () => setAsking(rating === -1) });
  };
  const busy = save.isPending || clear.isPending;
  return (
    <>
      <IconButton label="Helpful" aria-pressed={value?.rating === 1} disabled={busy} onClick={() => press(1)}><ThumbsUp /></IconButton>
      <IconButton label="Not helpful" aria-pressed={value?.rating === -1} disabled={busy} onClick={() => press(-1)}><ThumbsDown /></IconButton>
      <span className="muted fine">Your admin can read answers you rate.</span>
      {asking && (
        <form className="inline inline-fields feedback-form" onSubmit={(e) => {
          e.preventDefault();
          save.mutate({ rating: -1, comment: comment.trim() }, {
            onError, onSuccess: () => { setAsking(false); toast("Thanks. Your admin will see this."); },
          });
        }}>
          <TextField label="What should it have said?" maxLength={2000} value={comment} onChange={(e) => setComment(e.target.value)} />
          <Button type="submit" busy={save.isPending} disabled={!comment.trim()}>Send comment</Button>
        </form>
      )}
    </>
  );
}
