import { EllipsisVertical } from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";
import { useDeferredValue, useState } from "react";
import { api } from "../api/client";
import { useAction, useConfig, useLibrary, useLibrarySummary, useMe } from "../api/queries";
import type { LibraryDoc, Totals } from "../api/types";
import { acceptOf, DropZone, useUploader } from "../chat/Documents";
import { errorText, formatDate } from "../lib";
import { Badge, Button, Empty, IconButton, LoadError, Notice, Skeleton, useToast } from "../ui";
import { count, FilterBar, NO_FILTER, STATUS } from "../ui/documents";
import { FilePick } from "./ChatPage";
import { MenuButton } from "./Shell";

export function LibraryPage() {
  const me = useMe().data;
  const config = useConfig().data;
  const toast = useToast();
  const [filter, setFilter] = useState(NO_FILTER);
  const wanted = useDeferredValue(filter);
  const summary = useLibrarySummary();
  const docs = useLibrary(wanted);
  const uploader = useUploader();
  const retry = useAction(() => api<{ documents: number }>("POST", "/api/library/retry-failed"), [["docs"]]);
  const add = (files: File[]) => void uploader.add(files, () => Promise.resolve("/api/library"));

  const items = docs.data?.pages.flatMap((p) => p.items) ?? [];
  const total = summary.data?.reduce((n, t) => n + t.documents, 0);
  const filtered = JSON.stringify(wanted) !== JSON.stringify(NO_FILTER);
  const pick = <FilePick primary accept={acceptOf(config?.upload_extensions)} onFiles={add}>Add documents</FilePick>;
  return (
    <DropZone className="fill" onFiles={add}>
      <div className="page">
        <header className="page-head"><MenuButton /><h1>Library</h1>{pick}</header>
        <p className="muted">Everyone at {me?.company} can search these documents and ask about them in any chat.</p>
        {summary.data && (
          <Progress rows={summary.data} retry={me?.role === "admin" ? () => retry.mutate(undefined, {
            onSuccess: (r) => toast(`${count(r.documents)} documents will be read again.`),
            onError: (e) => toast(errorText(e), "bad"),
          }) : undefined} />
        )}
        {uploader.pending.length > 0 && (
          <p role="status">Uploading {uploader.pending[0]?.name}{uploader.pending.length > 1 && `, ${uploader.pending.length - 1} more to go`}</p>
        )}
        <section className="block">
          {(!!total || filtered) && <FilterBar value={filter} onChange={setFilter} />}
          {docs.isPending ? <Skeleton lines={6} /> : docs.error ? (
            <LoadError error={errorText(docs.error)} retry={() => docs.refetch()} />
          ) : items.length ? <DocTable docs={items} /> : filtered ? (
            <Empty title="No documents match" action={<Button onClick={() => setFilter(NO_FILTER)}>Clear the filters</Button>} />
          ) : (
            <Empty title="Start the company library">
              Add policies, manuals or contracts once, and everyone can ask about them. For whole folders, your
              server's operator can use the import command.
            </Empty>
          )}
          {docs.hasNextPage && (
            <div className="actions actions-start"><Button busy={docs.isFetchingNextPage} onClick={() => docs.fetchNextPage()}>Show more</Button></div>
          )}
        </section>
      </div>
    </DropZone>
  );
}

function Progress({ rows, retry }: { rows: Totals[]; retry?: () => void }) {
  const of = (status: string) => rows.find((r) => r.group === status)?.documents ?? 0;
  const waiting = of("pending") + of("processing");
  const failed = of("failed");
  const all = rows.reduce((n, r) => n + r.documents, 0);
  if (!waiting && !failed) return null;
  return (
    <div className="block">
      {waiting > 0 && (
        <div>
          <progress max={all} value={all - waiting} aria-label="Documents read" />
          <p role="status">{count(all - waiting)} of {count(all)} documents read. The rest are read in the background; you can leave this page.</p>
        </div>
      )}
      {failed > 0 && (
        <Notice tone="warn" action={retry && <Button size="sm" onClick={retry}>Read them again</Button>}>
          {count(failed)} {failed === 1 ? "document" : "documents"} couldn't be read.
        </Notice>
      )}
    </div>
  );
}

function DocTable({ docs }: { docs: LibraryDoc[] }) {
  return (
    <div className="table-scroll">
      <table className="table">
        <thead><tr>
          <th scope="col">Name</th><th scope="col">State</th><th scope="col" className="wide-only cell-num">Pages</th>
          <th scope="col" className="wide-only">Added</th><th scope="col"><span className="sr">Options</span></th>
        </tr></thead>
        <tbody>{docs.map((d) => <DocRow key={d.id} doc={d} />)}</tbody>
      </table>
    </div>
  );
}

function DocRow({ doc }: { doc: LibraryDoc }) {
  const me = useMe().data;
  const toast = useToast();
  const onError = (e: unknown) => toast(errorText(e), "bad");
  const remove = useAction(() => api("DELETE", `/api/library/${doc.id}`), [["docs"]]);
  const reindex = useAction(() => api("POST", `/api/library/${doc.id}/reindex`), [["docs"]]);
  const mayChange = me?.role === "admin" || me?.id === doc.user_id;
  return (
    <tr>
      <td className="cell-main">
        <a href={`/api/library/${doc.id}/file`} target="_blank" rel="noreferrer">{doc.filename}</a>
        {doc.status === "failed" && <span>{doc.error}</span>}
        {doc.flagged_chunks > 0 && <span>Contains text that tries to give the AI orders. It is ignored.</span>}
      </td>
      <td>
        <Badge tone={doc.status === "failed" ? "bad" : doc.status === "ready" ? "good" : "neutral"}>{STATUS[doc.status]}</Badge>
        {doc.origin === "correction" && <> <Badge>Verified answer</Badge></>}
      </td>
      <td className="wide-only cell-num">{doc.page_count === null ? "" : count(doc.page_count)}</td>
      <td className="wide-only"><time dateTime={doc.created_at}>{formatDate(doc.created_at)}</time></td>
      <td className="cell-end">
        {mayChange && (
          <Menu.Root>
            <Menu.Trigger asChild><IconButton label={`Options for ${doc.filename}`}><EllipsisVertical /></IconButton></Menu.Trigger>
            <Menu.Portal>
              <Menu.Content className="menu" align="end" sideOffset={4}>
                <Menu.Item className="menu-item" onSelect={() => reindex.mutate(undefined, { onError })}>Read again</Menu.Item>
                <Menu.Item className="menu-item menu-danger" onSelect={() => remove.mutate(undefined, { onError })}>Remove for everyone</Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        )}
      </td>
    </tr>
  );
}
