import {
  Bot, Building2, ExternalLink, Gauge, LayoutDashboard, LogOut, MessageSquareHeart, PanelLeft, Settings, ShieldCheck, Users, X,
  type LucideIcon,
} from "lucide-react";
import { Tabs } from "radix-ui";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@openrag/frontend/src/api/client";
import { queryClient, useMe } from "@openrag/frontend/src/api/queries";
import type { User } from "@openrag/frontend/src/api/types";
import { cx, errorText } from "@openrag/frontend/src/lib";
import { Button, Empty, IconButton, LoadError, Notice, Skeleton, TextField, useToast } from "@openrag/frontend/src/ui";
import { Logo } from "@openrag/frontend/src/ui/Logo";
import { CollapseButton, useCollapsed } from "@openrag/frontend/src/pages/Shell";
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
    <main className="auth">
      <div className="auth-form">
        <Logo />
        <h1>Sign in to administration</h1>
        <p className="muted">For your company's admins and the server's operator.</p>
        <form onSubmit={(e) => void submit(e)}>
          {error != null && <Notice>{errorText(error)}</Notice>}
          <TextField label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          <TextField label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          <Button type="submit" variant="primary" busy={busy}>Sign in</Button>
        </form>
        <p className="auth-foot">You use Google, Microsoft or GitHub? Sign in to OpenRAG first, then open this page again.</p>
      </div>
      <div className="specimen admin-specimen" aria-hidden="true">
        <ul className="admin-points">
          {ADMIN_POINTS.map(([Icon, title, text]) => (
            <li key={title}><span className="pict" aria-hidden><Icon /></span><span><strong>{title}</strong><span>{text}</span></span></li>
          ))}
        </ul>
      </div>
    </main>
  );
}

const TAB_ICONS: Record<string, LucideIcon> = {
  overview: LayoutDashboard, people: Users, agents: Bot, usage: Gauge, feedback: MessageSquareHeart,
  guardrails: ShieldCheck, settings: Settings, companies: Building2,
};

const ADMIN_POINTS: [LucideIcon, string, string][] = [
  [Users, "People and roles", "Invite colleagues, change roles, block access."],
  [Gauge, "Usage and limits", "Tokens per person over 5 hours, 24 hours and 7 days."],
  [ShieldCheck, "Quality and guardrails", "Ratings, feedback and every guardrail event."],
];

function Administration({ me }: { me: User }) {
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const [nav, setNav] = useState(false);
  const [collapsed, setCollapsed] = useCollapsed();
  const appUrl = usePortal().data?.app_url;
  useEffect(() => {
    if (!nav) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") setNav(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [nav]);
  const signOut = () => api("POST", "/api/auth/logout").then(
    () => { queryClient.clear(); queryClient.setQueryData(["me"], null); },
    (e: unknown) => toast(errorText(e), "bad"),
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
  if (!first) {
    return (
      <main className="center">
        <Empty title="This page is for admins" action={
          <div className="actions">
            {appUrl && <a className="btn btn-secondary" href={appUrl}>Open OpenRAG</a>}
            <Button onClick={() => void signOut()}>Sign out</Button>
          </div>
        }>Ask an admin of {me.company} to change your role.</Empty>
      </main>
    );
  }
  const current = tabs.find((t) => t.value === params.get("tab"))?.value ?? first.value;
  const choose = (tab: string) => { setParams({ tab }, { replace: true }); setNav(false); };
  return (
    <Tabs.Root value={current} onValueChange={choose} orientation="vertical" className={cx("shell", collapsed && "shell-collapsed")}>
        <a className="skip" href="#main">Skip to content</a>
        <nav className={cx("side", nav && "side-open")} aria-label="Administration">
          <div className="side-top">
            <Logo />
            <CollapseButton collapsed={collapsed} onClick={() => setCollapsed(!collapsed)} />
            <IconButton label="Close navigation" className="nav-toggle" onClick={() => setNav(false)}><X /></IconButton>
          </div>
          <p className="side-label">{me.role === "admin" ? `${me.company} administration` : "Server administration"}</p>
          <Tabs.List className="side-tabs" aria-label="Sections">
            {tabs.map((t) => {
              const Icon = TAB_ICONS[t.value] ?? LayoutDashboard;
              return (
                <Tabs.Trigger key={t.value} value={t.value} className="side-link" title={t.label}>
                  <span className={cx("pict", t.value === "agents" && "pict-agent")} aria-hidden><Icon /></span><span className="side-text">{t.label}</span>
                </Tabs.Trigger>
              );
            })}
          </Tabs.List>
          <div className="side-foot">
            {appUrl && <a className="side-link" href={appUrl}><span className="pict" aria-hidden><ExternalLink /></span><span className="side-text">Open OpenRAG</span></a>}
            <button type="button" className="side-link" onClick={() => void signOut()}><span className="pict" aria-hidden><LogOut /></span><span className="side-text">Sign out</span></button>
          </div>
        </nav>
        {nav && <button type="button" className="scrim" aria-label="Close navigation" onClick={() => setNav(false)} />}
        <main id="main" tabIndex={-1}>
          {tabs.map((t) => (
            <Tabs.Content key={t.value} value={t.value} className="admin-panel">
              <div className="page">
                <header className="page-head">
                  <IconButton label="Open navigation" className="nav-toggle" onClick={() => setNav(true)}><PanelLeft /></IconButton>
                  <h1>{t.label}</h1>
                </header>
                {t.panel}
              </div>
            </Tabs.Content>
          ))}
        </main>
    </Tabs.Root>
  );
}
