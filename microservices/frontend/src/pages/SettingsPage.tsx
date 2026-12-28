import { useState } from "react";
import { api } from "../api/client";
import { useAction, useApiKeys, useMe, useUsage } from "../api/queries";
import type { ApiKey } from "../api/types";
import { errorText, formatDate } from "../lib";
import { Button, Confirm, CopyButton, LoadError, Notice, Select, Skeleton, TextField, useToast } from "../ui";
import { MenuButton } from "./Shell";

export function SettingsPage() {
  const me = useMe().data;
  return (
    <div className="page narrow">
      <header className="page-head"><MenuButton /><h1>Settings</h1></header>
      <p className="muted">Signed in as {me?.email}, {me?.role === "admin" ? "an admin" : "a member"} of {me?.company}</p>
      <Appearance /><UsageBlock /><Password /><Keys />
    </div>
  );
}

function Appearance() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme ?? "system");
  const change = (value: string) => {
    setTheme(value);
    if (value === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = value;
    try { localStorage.setItem("openrag.theme", value); } catch { /* storage blocked: lasts for this visit */ }
  };
  return (
    <section className="block"><h2>Appearance</h2>
      <Select label="Theme" value={theme} onChange={(e) => change(e.target.value)}>
        <option value="system">Match my device</option><option value="light">Light</option><option value="dark">Dark</option>
      </Select>
    </section>
  );
}

function UsageBlock() {
  const usage = useUsage();
  const n = new Intl.NumberFormat();
  return (
    <section className="block"><h2>Usage today</h2>
      {usage.isPending ? <Skeleton lines={2} /> : usage.error ? <LoadError error={errorText(usage.error)} retry={() => usage.refetch()} /> : (
        <>
          <meter min={0} max={Math.max(usage.data.tokens_limit, 1)} high={usage.data.tokens_limit * 0.85} optimum={0} value={usage.data.tokens_used} aria-label="Tokens used today" />
          <p>{n.format(usage.data.tokens_used)} of {n.format(usage.data.tokens_limit)} tokens. Resets {new Date(usage.data.resets_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}.</p>
          <p className="muted">Includes questions asked through your public agents.</p>
        </>
      )}
    </section>
  );
}

function Password() {
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useAction(() => api("POST", "/api/me/password", { current_password: current, new_password: next }));
  return (
    <section className="block"><h2>Password</h2>
      <form onSubmit={(e) => {
        e.preventDefault();
        change.mutate(undefined, { onSuccess: () => { setCurrent(""); setNext(""); toast("Password changed. Other devices are signed out."); } });
      }}>
        {change.error && <Notice>{errorText(change.error)}</Notice>}
        <TextField label="Current password" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
        <TextField label="New password" type="password" autoComplete="new-password" required minLength={12} maxLength={128} hint="At least 12 characters." value={next} onChange={(e) => setNext(e.target.value)} />
        <div className="actions actions-start"><Button type="submit" busy={change.isPending}>Change password</Button></div>
      </form>
    </section>
  );
}

function Keys() {
  const toast = useToast();
  const keys = useApiKeys();
  const [name, setName] = useState("");
  const [days, setDays] = useState("90");
  const [fresh, setFresh] = useState<string | null>(null);
  const create = useAction((body: object) => api<ApiKey & { key: string }>("POST", "/api/me/api-keys", body), [["api-keys"]]);
  const revoke = useAction((id: string) => api("DELETE", `/api/me/api-keys/${id}`), [["api-keys"]]);
  return (
    <section className="block"><h2>API keys</h2>
      <p className="muted">For scripts and integrations. A key can do everything you can, except manage keys, people and your password. AI tools that speak MCP can search the company library at <code>{window.location.origin}/mcp</code> with a key as bearer token.</p>
      {fresh && (
        <Notice tone="good" action={<CopyButton text={fresh} label="Copy key" />}>
          Copy your key now. It won't be shown again.<code className="secret">{fresh}</code>
        </Notice>
      )}
      <form className="inline inline-fields" onSubmit={(e) => {
        e.preventDefault();
        create.mutate({ name: name.trim(), expires_in_days: days ? Number(days) : null }, { onSuccess: (k) => { setFresh(k.key); setName(""); } });
      }}>
        <TextField label="Name" required maxLength={100} placeholder="Nightly import" value={name} onChange={(e) => setName(e.target.value)} />
        <Select label="Expires" value={days} onChange={(e) => setDays(e.target.value)}>
          <option value="30">In 30 days</option><option value="90">In 90 days</option><option value="365">In a year</option><option value="">Never</option>
        </Select>
        <Button type="submit" busy={create.isPending} disabled={!name.trim()}>Create key</Button>
      </form>
      {create.error && <Notice>{errorText(create.error)}</Notice>}
      {keys.isPending ? <Skeleton lines={2} /> : keys.error ? <LoadError error={errorText(keys.error)} retry={() => keys.refetch()} /> : (
        <ul className="rows">{keys.data.map((k) => (
          <li key={k.id}>
            <span>{k.name}<code>{k.key_prefix}…</code></span>
            <span className="muted">{k.expires_at ? `Expires ${formatDate(k.expires_at)}` : "Never expires"}, {k.last_used_at ? `last used ${formatDate(k.last_used_at)}` : "not used yet"}</span>
            <Confirm trigger={<Button size="sm">Revoke</Button>} title={`Revoke ${k.name}?`} body="Anything using this key stops working immediately." action="Revoke key"
              onConfirm={() => revoke.mutate(k.id, { onError: (e) => toast(errorText(e), "bad") })} />
          </li>
        ))}</ul>
      )}
    </section>
  );
}
