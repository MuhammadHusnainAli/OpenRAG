import { Download, EllipsisVertical, FileUp, PanelRight } from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";
import { useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { docsPath, queryClient, useAction, useConfig, useDocs, useLibrarySummary, useMe, useSession } from "../api/queries";
import type { Session } from "../api/types";
import { ChatView } from "../chat/ChatView";
import { Composer } from "../chat/Composer";
import { acceptOf, DocumentList, DropZone, useUploader } from "../chat/Documents";
import { clearTurn, startTurn, stopTurn, useLiveTurn } from "../chat/live";
import { errorText } from "../lib";
import { withoutLiveTurn } from "../messages";
import { Button, Dialog, Empty, IconButton, LoadError, Skeleton, TextField, useToast } from "../ui";
import { MenuButton } from "./Shell";

export function ChatPage() {
  const { id } = useParams();
  // remount per conversation, but not when a new conversation receives its id
  const created = useRef<string | null>(null);
  const key = id && id !== created.current ? id : "new";
  return <Chat key={key} id={id} onCreated={(newId) => { created.current = newId; }} />;
}

function Chat({ id, onCreated }: { id?: string; onCreated: (id: string) => void }) {
  const me = useMe().data;
  const navigate = useNavigate();
  const toast = useToast();
  const config = useConfig().data;
  const session = useSession(id);
  const live = useLiveTurn(id ?? "");
  const docs = useDocs(id ? docsPath.session(id) : null);
  const uploader = useUploader();
  const inLibrary = useLibrarySummary().data?.find((t) => t.group === "ready")?.documents ?? 0;
  const [panel, setPanel] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const creating = useRef<Promise<string> | null>(null);

  /** The conversation is created by its first document or question, not by opening the page. */
  const ensureId = (): Promise<string> => {
    if (id) return Promise.resolve(id);
    creating.current ??= api<Session>("POST", "/api/sessions", {}).then(
      (s) => {
        onCreated(s.id);
        void queryClient.invalidateQueries({ queryKey: ["sessions"] });
        navigate(`/c/${s.id}`, { replace: true });
        return s.id;
      },
      (e: unknown) => { creating.current = null; throw e; },
    );
    return creating.current;
  };

  const ask = async (question: string) => {
    try {
      const sid = await ensureId();
      await startTurn({
        key: sid,
        path: `/api/sessions/${sid}/chat`,
        question,
        onEnd: (turn) => {
          void queryClient.invalidateQueries({ queryKey: ["sessions"] });
          if (turn.state !== "done") return;
          void queryClient.invalidateQueries({ queryKey: ["session", sid] }).then(() => clearTurn(sid));
        },
      });
    } catch (e) {
      toast(errorText(e), "bad");
    }
  };
  const retry = (question: string) => { if (id) clearTurn(id); void ask(question); };
  // a stopped or failed turn stays visible until the next question; its question is
  // already stored on the server, so drop the stored copy while showing the live one
  const stored = session.data?.messages ?? [];
  const messages = live ? withoutLiveTurn(stored, live.question) : stored;

  const addFiles = (files: File[]) => {
    setPanel(true);
    void uploader.add(files, async () => docsPath.session(await ensureId()));
  };

  if (session.error instanceof ApiError && session.error.status === 404) {
    return <Empty title="This chat doesn't exist" action={<Button onClick={() => navigate("/")}>Start a new one</Button>}>It may have been deleted.</Empty>;
  }
  if (session.error) return <div className="page"><LoadError error={errorText(session.error)} retry={() => session.refetch()} /></div>;

  const list = docs.data ?? [];
  const hasDocs = list.length + uploader.pending.length > 0;
  const reading = list.some((d) => d.status === "pending" || d.status === "processing");
  const documents = (
    <>
      {docs.error && <LoadError error={errorText(docs.error)} retry={() => docs.refetch()} />}
      {id && docs.isPending ? <Skeleton /> : hasDocs ? (
        <DocumentList docs={list} pending={uploader.pending} basePath={docsPath.session(id ?? "")} />
      ) : (
        <p className="panel-empty">Documents you add here belong to this chat only. Answers also use the company library.</p>
      )}
      <FilePick accept={acceptOf(config?.upload_extensions)} onFiles={addFiles}>Add documents</FilePick>
    </>
  );

  return (
    <DropZone className="fill" onFiles={addFiles}>
      <ChatView
        header={
          <header className="bar">
            <MenuButton />
            <h1 className="bar-title">{session.data?.title ?? "New chat"}</h1>
            {id && (
              <Menu.Root>
                <Menu.Trigger asChild><IconButton label="Chat options"><EllipsisVertical /></IconButton></Menu.Trigger>
                <Menu.Portal>
                  <Menu.Content className="menu" align="end" sideOffset={4}>
                    <Menu.Item className="menu-item" onSelect={() => setRenaming(true)}>Rename</Menu.Item>
                    <Menu.Item className="menu-item" asChild><a href={`/api/sessions/${id}/export`}><Download aria-hidden />Export as Markdown</a></Menu.Item>
                    <Menu.Item className="menu-item" asChild><a href={`/api/sessions/${id}/export?format=json`}><Download aria-hidden />Export as JSON</a></Menu.Item>
                  </Menu.Content>
                </Menu.Portal>
              </Menu.Root>
            )}
            <IconButton label="Show documents and sources" className="panel-toggle" onClick={() => setPanel(true)}><PanelRight /></IconButton>
          </header>
        }
        messages={messages}
        live={live}
        fileUrl={(doc) => `${docsPath.session(id ?? "")}/${doc}/file`}
        documents={documents}
        panelOpen={panel}
        onPanelChange={setPanel}
        onRetry={retry}
        intro={
          id && session.isPending ? <Skeleton lines={4} /> : hasDocs ? (
            <>
              <h2>Ask about {list.length === 1 ? list[0]?.filename : "your documents"}</h2>
              <p>Every claim in the answer links to the passage it came from.</p>
            </>
          ) : (
            <>
              <h2>{greeting(me?.display_name)}</h2>
              <p><strong>{inLibrary ? "Ask the company library." : "Add documents, then ask."}</strong> {inLibrary ? `${inLibrary.toLocaleString()} ${inLibrary === 1 ? "document is" : "documents are"} ready to search. You can also add files to this chat only. ` : ""}Answers use only what is in your documents, and every claim links to the passage it came from.</p>
              <FilePick primary accept={acceptOf(config?.upload_extensions)} onFiles={addFiles}>Choose documents</FilePick>
              {config && (
                <p className="fine">
                  {config.upload_extensions.map((e) => e.slice(1).toUpperCase()).filter((e) => e !== "HTM").join(", ")}, up to {config.max_upload_mb} MB each. You can also drop files anywhere here.
                </p>
              )}
            </>
          )
        }
        composer={
          <Composer
            placeholder="Ask a question"
            streaming={live?.state === "streaming"}
            accept={acceptOf(config?.upload_extensions)}
            onFiles={addFiles}
            onSend={(t) => { if (id) clearTurn(id); void ask(t); }}
            onStop={() => id && stopTurn(id)}
            note={reading && "Some documents are still being read. Answers may miss them."}
          />
        }
      />
      {id && session.data && (
        <Rename key={session.data.title} id={id} title={session.data.title} open={renaming} onOpenChange={setRenaming} />
      )}
    </DropZone>
  );
}

export function FilePick({ accept, onFiles, children, primary }: {
  accept?: string; onFiles: (files: File[]) => void; children: string; primary?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input ref={input} type="file" hidden multiple accept={accept}
        onChange={(e) => { onFiles([...(e.target.files ?? [])]); e.target.value = ""; }} />
      <Button variant={primary ? "primary" : "secondary"} onClick={() => input.current?.click()}><FileUp aria-hidden />{children}</Button>
    </>
  );
}

function Rename({ id, title, open, onOpenChange }: {
  id: string; title: string; open: boolean; onOpenChange: (open: boolean) => void;
}) {
  const [value, setValue] = useState(title);
  const rename = useAction((t: string) => api("PATCH", `/api/sessions/${id}`, { title: t }), [["sessions"], ["session", id]]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Rename chat">
      <form onSubmit={(e) => {
        e.preventDefault();
        rename.mutate(value.trim(), { onSuccess: () => onOpenChange(false) });
      }}>
        <TextField label="Name" value={value} maxLength={200} required autoFocus
          onChange={(e) => setValue(e.target.value)} error={rename.error && errorText(rename.error)} />
        <div className="actions"><Button type="submit" variant="primary" busy={rename.isPending} disabled={!value.trim()}>Rename</Button></div>
      </form>
    </Dialog>
  );
}

function greeting(name?: string | null) {
  const hour = new Date().getHours();
  const part = hour < 5 ? "Good evening" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const first = name?.trim().split(/\s+/)[0];
  return first ? `${part}, ${first}` : part;
}
