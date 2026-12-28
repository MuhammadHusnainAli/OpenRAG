import { ChevronRight, EllipsisVertical, FileText, Folder as FolderIcon, FolderPlus, Library } from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";
import { Fragment, useDeferredValue, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useAction, useConfig, useFolders, useLibrary, useLibrarySummary, useMe } from "../api/queries";
import type { Folder, LibraryDoc, Totals } from "../api/types";
import { acceptOf, DropZone, useUploader } from "../chat/Documents";
import { errorText, formatDate } from "../lib";
import { Badge, Button, Dialog, Empty, IconButton, LoadError, Notice, Skeleton, TextField, useToast } from "../ui";
import { count, FilterBar, NO_FILTER, STATUS } from "../ui/documents";
import { FilePick } from "./ChatPage";
import { MenuButton } from "./Shell";

export function LibraryPage() {
  const me = useMe().data;
  const config = useConfig().data;
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const here = params.get("folder");
  const open = (id: string | null) => setParams(id ? { folder: id } : {});
  const [filter, setFilter] = useState(NO_FILTER);
  const wanted = useDeferredValue(filter);
  const filtered = JSON.stringify(wanted) !== JSON.stringify(NO_FILTER);
  const summary = useLibrarySummary();
  const folders = useFolders();
  // a search looks in every folder; otherwise only in the one that is open
  const docs = useLibrary(wanted, filtered ? "" : here ?? "root");
  const uploader = useUploader();
  const [making, setMaking] = useState(false);
  const retry = useAction(() => api<{ documents: number }>("POST", "/api/library/retry-failed"), [["docs"]]);
  const add = (files: File[]) =>
    void uploader.add(files, () => Promise.resolve("/api/library"), here ? { folder_id: here } : {});

  const all = folders.data ?? [];
  const byId = new Map(all.map((f) => [f.id, f]));
  const trail = pathOf(here, byId);
  const current = here ? byId.get(here) : undefined;
  const gone = !!here && !!folders.data && !current;
  useEffect(() => { if (gone) setParams({}); }, [gone, setParams]);     // removed meanwhile
  const children = filtered ? [] : all.filter((f) => f.parent_id === here);
  const items = docs.data?.pages.flatMap((p) => p.items) ?? [];
  const total = summary.data?.reduce((n, t) => n + t.documents, 0);
  const pick = <FilePick primary accept={acceptOf(config?.upload_extensions)} onFiles={add}>Add documents</FilePick>;
  return (
    <DropZone className="fill" onFiles={add}>
      <div className="page">
        <header className="page-head">
          <MenuButton /><h1>{current?.name ?? "Library"}</h1>
          <Button onClick={() => setMaking(true)}><FolderPlus aria-hidden />New folder</Button>
          {pick}
        </header>
        {here && <nav className="crumbs" aria-label="Folders">
          <button type="button" className="crumb" onClick={() => open(null)} aria-current={here ? undefined : "page"}>
            <Library aria-hidden />Library
          </button>
          {trail.map((f) => (
            <Fragment key={f.id}>
              <ChevronRight aria-hidden className="crumb-sep" />
              <button type="button" className="crumb" onClick={() => open(f.id)} aria-current={f.id === here ? "page" : undefined}>{f.name}</button>
            </Fragment>
          ))}
        </nav>}
        {!here && <p className="muted">Everyone at {me?.company} can search these documents and ask about them in any chat.</p>}
        {summary.data && !here && (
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
          {filtered && <p className="muted">Searching every folder.</p>}
          {docs.isPending || folders.isPending ? <Skeleton lines={6} /> : docs.error ? (
            <LoadError error={errorText(docs.error)} retry={() => docs.refetch()} />
          ) : items.length || children.length ? (
            <DocTable folders={children} docs={items} all={all} onOpen={open} showPlace={filtered} />
          ) : filtered ? (
            <Empty title="No documents match" action={<Button onClick={() => setFilter(NO_FILTER)}>Clear the filters</Button>} />
          ) : here ? (
            <Empty title="This folder is empty">Drop files here, or add a folder inside it.</Empty>
          ) : (
            <Empty title="Start the company library">
              Make folders for teams or topics, then add policies, manuals or contracts once, and everyone can ask about
              them. For whole folders on disk, your server's operator can use the import command.
            </Empty>
          )}
          {docs.hasNextPage && (
            <div className="actions actions-start"><Button busy={docs.isFetchingNextPage} onClick={() => docs.fetchNextPage()}>Show more</Button></div>
          )}
        </section>
      </div>
      <FolderDialog open={making} onOpenChange={setMaking} parent={here} />
    </DropZone>
  );
}

/** From the top level down to the folder, both ends included. */
function pathOf(id: string | null, byId: Map<string, Folder>): Folder[] {
  const out: Folder[] = [];
  for (let f = id ? byId.get(id) : undefined; f && out.length < 50; f = f.parent_id ? byId.get(f.parent_id) : undefined) out.unshift(f);
  return out;
}

const placeName = (id: string | null, byId: Map<string, Folder>) =>
  ["Library", ...pathOf(id, byId).map((f) => f.name)].join(" / ");

function FolderDialog({ open, onOpenChange, parent, folder }: {
  open: boolean; onOpenChange: (open: boolean) => void; parent?: string | null; folder?: Folder;
}) {
  const [value, setValue] = useState(folder?.name ?? "");
  const save = useAction(
    (name: string) => folder
      ? api("PATCH", `/api/library/folders/${folder.id}`, { name })
      : api("POST", "/api/library/folders", { name, parent_id: parent ?? null }),
    [["docs", "folders"]],
  );
  return (
    <Dialog open={open} onOpenChange={(o) => { onOpenChange(o); if (!o) { setValue(folder?.name ?? ""); save.reset(); } }}
      title={folder ? "Rename folder" : "New folder"}>
      <form onSubmit={(e) => {
        e.preventDefault();
        save.mutate(value.trim(), { onSuccess: () => { onOpenChange(false); if (!folder) setValue(""); } });
      }}>
        <TextField label="Name" value={value} maxLength={120} required autoFocus placeholder="HR policies"
          onChange={(e) => setValue(e.target.value.replace(/[/\\]/g, ""))} error={save.error && errorText(save.error)} />
        <div className="actions"><Button type="submit" variant="primary" busy={save.isPending} disabled={!value.trim()}>{folder ? "Rename" : "Create folder"}</Button></div>
      </form>
    </Dialog>
  );
}

function MoveDialog({ open, onOpenChange, doc, all }: {
  open: boolean; onOpenChange: (open: boolean) => void; doc: LibraryDoc; all: Folder[];
}) {
  const byId = new Map(all.map((f) => [f.id, f]));
  const [target, setTarget] = useState(doc.folder_id ?? "");
  const move = useAction((folder_id: string | null) => api("PATCH", `/api/library/${doc.id}`, { folder_id }), [["docs"]]);
  const places = [{ id: "", label: "Library (top level)" }, ...all.map((f) => ({ id: f.id, label: placeName(f.id, byId) }))]
    .sort((a, b) => a.label.localeCompare(b.label));
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Move document" description={doc.filename}>
      <form onSubmit={(e) => { e.preventDefault(); move.mutate(target || null, { onSuccess: () => onOpenChange(false) }); }}>
        <div className="field">
          <label htmlFor="move-target">Folder</label>
          <select id="move-target" className="input" value={target} onChange={(e) => setTarget(e.target.value)} autoFocus>
            {places.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
          {move.error && <p className="field-error">{errorText(move.error)}</p>}
        </div>
        <div className="actions"><Button type="submit" variant="primary" busy={move.isPending}>Move</Button></div>
      </form>
    </Dialog>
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

function DocTable({ folders, docs, all, onOpen, showPlace }: {
  folders: Folder[]; docs: LibraryDoc[]; all: Folder[]; onOpen: (id: string) => void; showPlace: boolean;
}) {
  const byId = new Map(all.map((f) => [f.id, f]));
  return (
    <div className="table-scroll">
      <table className="table">
        <thead><tr>
          <th scope="col">Name</th><th scope="col">State</th><th scope="col" className="wide-only cell-num">Pages</th>
          <th scope="col" className="wide-only">Added</th><th scope="col"><span className="sr">Options</span></th>
        </tr></thead>
        <tbody>
          {folders.map((f) => <FolderRow key={f.id} folder={f} all={all} onOpen={() => onOpen(f.id)} />)}
          {docs.map((d) => <DocRow key={d.id} doc={d} all={all} place={showPlace ? placeName(d.folder_id, byId) : undefined} />)}
        </tbody>
      </table>
    </div>
  );
}

function FolderRow({ folder, all, onOpen }: { folder: Folder; all: Folder[]; onOpen: () => void }) {
  const me = useMe().data;
  const toast = useToast();
  const [renaming, setRenaming] = useState(false);
  const remove = useAction(() => api("DELETE", `/api/library/folders/${folder.id}`), [["docs", "folders"]]);
  const inside = all.filter((f) => f.parent_id === folder.id).length;
  const mayChange = me?.role === "admin" || me?.id === folder.created_by;
  const parts = [inside && `${count(inside)} ${inside === 1 ? "folder" : "folders"}`,
    `${count(folder.documents)} ${folder.documents === 1 ? "document" : "documents"}`].filter(Boolean);
  return (
    <tr className="row-folder">
      <td className="cell-main">
        <button type="button" className="folder-link" onClick={onOpen}>
          <span className="folder-icon" aria-hidden><FolderIcon /></span>
          <span><strong>{folder.name}</strong><span className="muted">{parts.join(", ")}</span></span>
        </button>
      </td>
      <td><Badge>Folder</Badge></td>
      <td className="wide-only cell-num" />
      <td className="wide-only"><time dateTime={folder.created_at}>{formatDate(folder.created_at)}</time></td>
      <td className="cell-end">
        {mayChange && (
          <Menu.Root>
            <Menu.Trigger asChild><IconButton label={`Options for ${folder.name}`}><EllipsisVertical /></IconButton></Menu.Trigger>
            <Menu.Portal>
              <Menu.Content className="menu" align="end" sideOffset={4}>
                <Menu.Item className="menu-item" onSelect={() => setRenaming(true)}>Rename</Menu.Item>
                <Menu.Item className="menu-item menu-danger" onSelect={() => remove.mutate(undefined, { onError: (e) => toast(errorText(e), "bad") })}>
                  Delete folder
                </Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        )}
        <FolderDialog open={renaming} onOpenChange={setRenaming} folder={folder} />
      </td>
    </tr>
  );
}

function DocRow({ doc, all, place }: { doc: LibraryDoc; all: Folder[]; place?: string }) {
  const me = useMe().data;
  const toast = useToast();
  const onError = (e: unknown) => toast(errorText(e), "bad");
  const remove = useAction(() => api("DELETE", `/api/library/${doc.id}`), [["docs"]]);
  const reindex = useAction(() => api("POST", `/api/library/${doc.id}/reindex`), [["docs"]]);
  const [moving, setMoving] = useState(false);
  const mayChange = me?.role === "admin" || me?.id === doc.user_id;
  return (
    <tr>
      <td className="cell-main">
        <a href={`/api/library/${doc.id}/file`} target="_blank" rel="noreferrer" className="doc-link"><FileText aria-hidden />{doc.filename}</a>
        {place && <span>{place}</span>}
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
                <Menu.Item className="menu-item" onSelect={() => setMoving(true)}>Move to folder</Menu.Item>
                <Menu.Item className="menu-item" onSelect={() => reindex.mutate(undefined, { onError })}>Read again</Menu.Item>
                <Menu.Item className="menu-item menu-danger" onSelect={() => remove.mutate(undefined, { onError })}>Remove for everyone</Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        )}
        {mayChange && <MoveDialog open={moving} onOpenChange={setMoving} doc={doc} all={all} />}
      </td>
    </tr>
  );
}
