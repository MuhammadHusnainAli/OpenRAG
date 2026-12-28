import type { Link, Root, Text } from "mdast";
import { describe, expect, it } from "vitest";
import { createSseParser } from "./api/client";
import { filterQuery } from "./api/queries";
import { remarkCitations } from "./chat/citations";
import { ageGroup, formatBytes } from "./lib";
import { withoutLiveTurn } from "./messages";

describe("SSE parser", () => {
  it("joins frames split across chunks", () => {
    const parse = createSseParser();
    expect(parse('data: {"tok')).toEqual([]);
    expect(parse('en":"a\\n\\nb"}\n\ndata: {"token":"c"}\n\n')).toEqual([{ token: "a\n\nb" }, { token: "c" }]);
  });
});

describe("document filters", () => {
  const none = { name: "", file_type: "", uploaded_from: "", uploaded_to: "", status: "", mine: false };
  it("sends only what is set", () => {
    expect(filterQuery(none)).toBe("");
    expect(filterQuery({ ...none, name: "a&b", mine: true }, { group_by: "month" })).toBe("group_by=month&name=a%26b&mine=true");
  });
});

describe("citation marks", () => {
  const run = (value: string) => {
    const tree: Root = { type: "root", children: [{ type: "paragraph", children: [{ type: "text", value }] }] };
    remarkCitations()(tree);
    const p = tree.children[0];
    return p?.type === "paragraph" ? (p.children as (Text | Link)[]).map((c) => (c.type === "link" ? c.url : c.value)) : [];
  };
  it("splits single, adjacent and grouped markers", () => {
    expect(run("Yes [1][2]. No [3, 4]!")).toEqual(["Yes", "#cite-1", "#cite-2", ". No", "#cite-3", "#cite-4", "!"]);
  });
  it("leaves other brackets alone", () => expect(run("a[i] and [x]")).toEqual(["a[i] and [x]"]));
});

describe("helpers", () => {
  it("hides the stored copy of a live turn, but not an older identical question", () => {
    const m = (role: string, content: string) => ({ role, content });
    const stored = [m("user", "a"), m("assistant", "1"), m("user", "b")];
    expect(withoutLiveTurn(stored, "b")).toEqual(stored.slice(0, 2));
    expect(withoutLiveTurn(stored, "a")).toEqual(stored);
  });
  it("groups by calendar day", () => {
    const now = new Date(2026, 5, 15, 9);
    expect(ageGroup(new Date(2026, 5, 15, 0, 1).toISOString(), now)).toBe("Today");
    expect(ageGroup(new Date(2026, 5, 14, 23, 59).toISOString(), now)).toBe("Yesterday");
    expect(ageGroup(new Date(2026, 5, 10).toISOString(), now)).toBe("Previous 7 days");
  });
  it("formats sizes", () => expect([512, 2048, 5_242_880].map(formatBytes)).toEqual(["512 B", "2 KB", "5.0 MB"]));
});
