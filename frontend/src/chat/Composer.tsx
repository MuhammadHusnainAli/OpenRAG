import { ArrowUp, Paperclip, Square } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { IconButton } from "../ui";

export function Composer({ placeholder, streaming, disabled, accept, note, onSend, onStop, onFiles }: {
  placeholder: string;
  streaming: boolean;
  disabled?: boolean;
  accept?: string;
  note?: ReactNode;
  onSend: (text: string) => void;
  onStop: () => void;
  onFiles?: (files: File[]) => void;
}) {
  const [text, setText] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const ready = text.trim().length > 0 && !streaming && !disabled;

  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);

  const send = () => {
    if (!ready) return;
    onSend(text.trim());
    setText("");
  };

  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
      <div className="composer-box">
        {onFiles && (
          <>
            <input
              ref={files} type="file" multiple hidden accept={accept}
              onChange={(e) => {
                onFiles([...(e.target.files ?? [])]);
                e.target.value = "";
              }}
            />
            <IconButton label="Add documents" onClick={() => files.current?.click()}><Paperclip /></IconButton>
          </>
        )}
        <textarea
          ref={area} rows={1} value={text} maxLength={8000} autoFocus
          aria-label="Your question" placeholder={placeholder} disabled={disabled}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              send();
            }
          }}
        />
        {streaming ? (
          <button type="button" className="send" aria-label="Stop answering" title="Stop answering" onClick={onStop}>
            <Square aria-hidden fill="currentColor" />
          </button>
        ) : (
          <button type="submit" className="send" aria-label="Send question" title="Send question" disabled={!ready}>
            <ArrowUp aria-hidden />
          </button>
        )}
      </div>
      {note && <div className="composer-note">{note}</div>}
    </form>
  );
}
