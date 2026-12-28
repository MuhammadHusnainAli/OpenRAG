import { ArrowUpRight, CornerDownRight } from "lucide-react";
import { useEffect, useRef } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Citation, SearchHit } from "../api/types";
import { cx } from "../lib";

const place = (c: { page: number | null; section: string | null }) =>
  [c.page && `Page ${c.page}`, c.section].filter(Boolean).join(", ");

function Quote({ text }: { text: string }) {
  return (
    <blockquote>
      {text.includes("| --- |") ? (
        <div className="table-scroll">
          <Markdown remarkPlugins={[remarkGfm]} components={{ img: () => null }}>{text}</Markdown>
        </div>
      ) : (
        <span>{text}</span>
      )}
    </blockquote>
  );
}

/** The passages an answer rests on. Document text is set in the document typeface so it
 *  is never mistaken for something the assistant wrote. */
export function Evidence({ citations, active, onSelect, fileUrl }: {
  citations: Citation[];
  active?: number;
  onSelect: (n: number) => void;
  fileUrl?: (documentId: string) => string;
}) {
  const current = useRef<HTMLLIElement>(null);
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [active, citations]);
  return (
    <ol className="evidence">
      {citations.map((c) => {
        const open = active === c.n;
        return (
          <li key={c.n} ref={open ? current : undefined} className={cx("passage", open && "passage-active")}>
            <button type="button" className="passage-head" aria-expanded={open} onClick={() => onSelect(c.n)}>
              <span className={cx("cite", open && "cite-active")}>{c.n}</span>
              <span className="passage-title">
                <strong>{c.source}</strong>
                {place(c) && <span className="passage-place"><CornerDownRight aria-hidden />{place(c)}</span>}
              </span>
            </button>
            <Quote text={c.text} />
            {open && fileUrl && (
              <a className="passage-link" target="_blank" rel="noreferrer"
                href={`${fileUrl(c.document_id)}${c.page ? `#page=${c.page}` : ""}`}>
                Open original<ArrowUpRight aria-hidden />
              </a>
            )}
          </li>
        );
      })}
    </ol>
  );
}

export function Hits({ hits }: { hits: SearchHit[] }) {
  return (
    <ol className="evidence">
      {hits.map((h, i) => (
        <li key={`${h.document_id}-${h.chunk_index}`} className="passage passage-open">
          <div className="passage-head">
            <span className="rank">{i + 1}</span>
            <span className="passage-title"><strong>{h.source}</strong>{place(h) && <span className="passage-place"><CornerDownRight aria-hidden />{place(h)}</span>}</span>
          </div>
          <Quote text={h.text} />
        </li>
      ))}
    </ol>
  );
}
