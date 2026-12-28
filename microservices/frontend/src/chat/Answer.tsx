import { memo } from "react";
import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Citation } from "../api/types";
import { cx } from "../lib";
import { CITE_PREFIX, remarkCitations } from "./citations";

const plugins = [remarkGfm, remarkCitations];

export const Answer = memo(function Answer({ text, citations, active, onCite }: {
  text: string;
  citations: Citation[];
  active?: number;
  onCite?: (n: number) => void;
}) {
  const components: Components = {
    a({ href, children }) {
      if (!href?.startsWith(CITE_PREFIX)) {
        return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
      }
      const n = Number(href.slice(CITE_PREFIX.length));
      const source = citations.find((c) => c.n === n);
      if (!source || !onCite) return <span className="cite cite-pending">{n}</span>;
      const where = `${source.source}${source.page ? `, page ${source.page}` : ""}`;
      return (
        <button
          type="button"
          className={cx("cite", active === n && "cite-active")}
          aria-label={`Source ${n}: ${where}`}
          aria-pressed={active === n}
          title={where}
          onClick={() => onCite(n)}
        >
          {n}
        </button>
      );
    },
    table: ({ children }) => <div className="table-scroll"><table>{children}</table></div>,
    img: () => null, // a remote image in an answer would leak that it was read
  };
  return (
    <div className="prose">
      <Markdown remarkPlugins={plugins} components={components}>{text}</Markdown>
    </div>
  );
});
