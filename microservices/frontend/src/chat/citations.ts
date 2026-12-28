import type { Root, Text, Link } from "mdast";
import { SKIP, visit } from "unist-util-visit";

const MARKER = /\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]/g;
export const CITE_PREFIX = "#cite-";

/** Turns "[2]" and "[1, 3]" in prose into links the renderer draws as citation marks.
 *  Works on parsed text nodes, so code and real links are left alone. */
export function remarkCitations() {
  return (tree: Root) => {
    visit(tree, "text", (node: Text, index, parent) => {
      if (!parent || index === undefined || parent.type === "link") return;
      const parts: (Text | Link)[] = [];
      let last = 0;
      for (const match of node.value.matchAll(MARKER)) {
        const before = node.value.slice(last, match.index).replace(/ $/, "");
        if (before) parts.push({ type: "text", value: before });
        for (const n of (match[1] ?? "").split(",")) {
          const value = n.trim();
          parts.push({ type: "link", url: CITE_PREFIX + value, children: [{ type: "text", value }] });
        }
        last = match.index + match[0].length;
      }
      if (!parts.length) return;
      if (last < node.value.length) parts.push({ type: "text", value: node.value.slice(last) });
      parent.children.splice(index, 1, ...parts);
      return [SKIP, index + parts.length];
    });
  };
}
