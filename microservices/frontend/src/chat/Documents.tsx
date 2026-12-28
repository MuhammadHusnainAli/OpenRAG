import { useQueryClient } from "@tanstack/react-query";
import { EllipsisVertical, FileText, FileUp, LoaderCircle } from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";
import { useRef, useState, type DragEvent, type ReactNode } from "react";
import { api, upload } from "../api/client";
import { useAction, useConfig } from "../api/queries";
import type { Doc } from "../api/types";
import { cx, errorText, formatBytes } from "../lib";
import { Button, IconButton, useToast } from "../ui";

export const acceptOf = (extensions?: string[]) => extensions?.join(",");

/** Uploads one file after another and reports each failure by name. */
export function useUploader() {
  const [pending, setPending] = useState<{ id: string; name: string }[]>([]);
  const client = useQueryClient();
  const config = useConfig().data;
  const toast = useToast();

  const add = async (files: File[], getPath: () => Promise<string>, fields: Record<string, string> = {}) => {
    const valid = files.filter((f) => {
      const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
      if (config && !config.upload_extensions.includes(ext)) {
        toast(`${f.name}: this file type isn't supported.`, "bad");
        return false;
      }
      if (config && f.size > config.max_upload_mb * 1024 * 1024) {
        toast(`${f.name} is larger than ${config.max_upload_mb} MB.`, "bad");
        return false;
      }
      return true;
    });
    if (!valid.length) return;
    const queue = valid.map((file) => ({ id: crypto.randomUUID(), name: file.name, file }));
    setPending((p) => [...p, ...queue]);
    let path: string;
    try {
      path = await getPath();
    } catch (e) {
      toast(errorText(e), "bad");
      setPending((p) => p.filter((x) => !queue.some((q) => q.id === x.id)));
      return;
    }
    for (const { id, name, file } of queue) {
      try {
        const doc = await upload<Doc & { duplicate?: boolean }>(path, file, fields);
        if (doc.duplicate) toast(`${name} is already in the library.`);
        await client.invalidateQueries({ queryKey: ["docs"] });
      } catch (e) {
        toast(`${name}: ${errorText(e)}`, "bad");
      }
      setPending((p) => p.filter((x) => x.id !== id));
    }
  };
  return { pending, add };
}

export function DropZone({ onFiles, className, children }: {
  onFiles: (files: File[]) => void; className?: string; children: ReactNode;
}) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);
  const hasFiles = (e: DragEvent) => e.dataTransfer.types.includes("Files");
  const move = (by: number) => {
    depth.current = Math.max(0, depth.current + by);
    setOver(depth.current > 0);
  };
  return (
    // Drag and drop is a shortcut; the file button does the same for everyone else.
    <div
      className={cx("dropzone", className)}
      onDragEnter={(e) => { if (hasFiles(e)) move(1); }}
      onDragLeave={(e) => { if (hasFiles(e)) move(-1); }}
      onDragOver={(e) => { if (hasFiles(e)) e.preventDefault(); }}
      onDrop={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        depth.current = 0;
        setOver(false);
        onFiles([...e.dataTransfer.files]);
      }}
    >
      {children}
      {over && <div className="drop-hint"><FileUp aria-hidden />Drop to add these documents</div>}
    </div>
  );
}

export function docState(doc: Doc): string {
  if (doc.status === "pending") return "Waiting to be read";
  if (doc.status === "processing") return "Reading and indexing";
  if (doc.status === "failed") return doc.error ?? "Couldn't be read";
  return `${formatBytes(doc.size_bytes)}, ${doc.chunk_count} ${doc.chunk_count === 1 ? "passage" : "passages"}`;
}

export function DocumentList({ docs, pending, basePath, readOnly }: {
  docs: Doc[];
  pending: { id: string; name: string }[];
  basePath: string;
  readOnly?: boolean;
}) {
  const toast = useToast();
  const onError = (e: unknown) => toast(errorText(e), "bad");
  const invalidate = [["docs"]];
  const remove = useAction((id: string) => api("DELETE", `${basePath}/${id}`), invalidate);
  const reindex = useAction((id: string) => api("POST", `${basePath}/${id}/reindex`), invalidate);
  return (
    <ul className="docs">
      {docs.map((d) => {
        const busy = d.status === "pending" || d.status === "processing";
        return (
          <li key={d.id} className="doc">
            {busy ? <LoaderCircle className="spin" aria-hidden /> : <FileText aria-hidden />}
            <div className="doc-main">
              <a href={`${basePath}/${d.id}/file`} target="_blank" rel="noreferrer" title={d.filename}>{d.filename}</a>
              <span className={cx("doc-state", d.status === "failed" && "text-bad")}>{docState(d)}</span>
            </div>
            {d.status === "failed" && (
              <Button size="sm" busy={reindex.isPending} onClick={() => reindex.mutate(d.id, { onError })}>Retry</Button>
            )}
            {!readOnly && (
              <Menu.Root>
                <Menu.Trigger asChild><IconButton label={`Options for ${d.filename}`}><EllipsisVertical /></IconButton></Menu.Trigger>
                <Menu.Portal>
                  <Menu.Content className="menu" align="end" sideOffset={4}>
                    <Menu.Item className="menu-item" onSelect={() => reindex.mutate(d.id, { onError })}>Read again</Menu.Item>
                    <Menu.Item className="menu-item menu-danger" onSelect={() => remove.mutate(d.id, { onError })}>Remove document</Menu.Item>
                  </Menu.Content>
                </Menu.Portal>
              </Menu.Root>
            )}
          </li>
        );
      })}
      {pending.map((p) => (
        <li key={p.id} className="doc">
          <LoaderCircle className="spin" aria-hidden />
          <div className="doc-main"><span className="doc-name">{p.name}</span><span className="doc-state">Uploading</span></div>
        </li>
      ))}
    </ul>
  );
}
