import { useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@openrag/frontend/src/api/client";
import { queryClient, useMe } from "@openrag/frontend/src/api/queries";
import type { User } from "@openrag/frontend/src/api/types";
import { errorText } from "@openrag/frontend/src/lib";
import { Button, Empty, LoadError, Notice, Skeleton, TabPanel, Tabs, TextField, useToast } from "@openrag/frontend/src/ui";
import { Logo } from "@openrag/frontend/src/ui/Logo";
import { AgentsTab } from "./Agents";
import { CompaniesTab } from "./Companies";
import { OverviewTab } from "./Overview";
import { PeopleTab } from "./People";
import { FeedbackTab, GuardrailsTab } from "./Quality";
import { usePortal } from "./queries";
import { SettingsTab } from "./Settings";
import { UsageTab } from "./Usage";

export function Portal() {
  const me = useMe();
  if (me.isPending) return <div className="page"><Skeleton /></div>;
  if (me.error) return <div className="page"><LoadError error={errorText(me.error)} retry={() => me.refetch()} /></div>;
  if (!me.data) return <SignIn />;
  return <Administration me={me.data} />;
}

function SignIn() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("POST", "/api/auth/login", { email, password });
      queryClient.setQueryData(["me"], await api<User>("GET", "/api/me"));
    } catch (err) { setError(err); setBusy(false); }
  };
  return (
    <main className="center">
      <div className="auth-form">
        <Logo />
        <h1>Sign in to administration</h1>
        <form onSubmit={(e) => void submit(e)}>
          {error != null && <Notice>{errorText(error)}</Notice>}
          <TextField label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          <TextField label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          <Button type="submit" variant="primary" busy={busy}>Sign in</Button>
        </form>
        <p className="muted">You use Google, Microsoft or GitHub? Sign in to OpenRAG first, then open this page again.</p>
      </div>
    </main>
  );
}

function Administration({ me }: { me: User }) {
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const appUrl = usePortal().data?.app_url;
  const signOut = () => api("POST", "/api/auth/logout").then(
    () => { queryClient.clear(); queryClient.setQueryData(["me"], null); },
    (e: unknown) => toast(errorText(e), "bad"),
  );
  const actions = (
    <div className="actions">
      {appUrl && <a className="btn btn-secondary" href={appUrl}>Open OpenRAG</a>}
      <Button onClick={() => void signOut()}>Sign out</Button>
    </div>
  );
  const tabs: { value: string; label: string; panel: ReactNode }[] = [
    ...(me.role === "admin" ? [
      { value: "overview", label: "Overview", panel: <OverviewTab /> },
      { value: "people", label: "People", panel: <PeopleTab /> },
      { value: "agents", label: "Agents", panel: <AgentsTab /> },
      { value: "usage", label: "Usage", panel: <UsageTab /> },
      { value: "feedback", label: "Feedback", panel: <FeedbackTab /> },
      { value: "guardrails", label: "Guardrails", panel: <GuardrailsTab /> },
      { value: "settings", label: "Settings", panel: <SettingsTab /> },
    ] : []),
    ...(me.is_superuser ? [{ value: "companies", label: "All companies", panel: <CompaniesTab /> }] : []),
  ];
  const first = tabs[0];
  if (!first) return <main className="center"><Empty title="This page is for admins" action={actions}>Ask an admin of {me.company} to change your role.</Empty></main>;
  const current = tabs.find((t) => t.value === params.get("tab"))?.value ?? first.value;
  return (
    <main className="admin">
      <header className="bar"><Logo /><h1 className="bar-title">{me.role === "admin" ? me.company : "Server"}</h1><span className="grow" />{actions}</header>
      <Tabs label="Administration" value={current} onChange={(tab) => setParams({ tab }, { replace: true })} tabs={tabs}>
        {tabs.map((t) => <TabPanel key={t.value} value={t.value}><div className="page">{t.panel}</div></TabPanel>)}
      </Tabs>
    </main>
  );
}
