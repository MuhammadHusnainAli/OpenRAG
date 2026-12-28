import { ArrowLeft, Bot, Library, LogOut, MessageSquarePlus, PanelLeft, PanelLeftClose, PanelLeftOpen, Settings, Trash2, X } from "lucide-react";
import { DropdownMenu as Menu } from "radix-ui";
import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { queryClient, useAction, useMe, useSessions } from "../api/queries";
import type { Session, User } from "../api/types";
import { resetTurns } from "../chat/live";
import { ageGroup, cx, errorText } from "../lib";
import { Logo } from "../ui/Logo";
import { Confirm, IconButton, LoadError, Skeleton, useToast } from "../ui";

const NavContext = createContext<() => void>(() => undefined);
export const MenuButton = () => {
  const open = useContext(NavContext);
  return <IconButton label="Open navigation" className="nav-toggle" onClick={open}><PanelLeft /></IconButton>;
};

/** On an agent's own pages the sidebar steps aside; this leads back to the list. */
export const BackButton = ({ to = "/agents", label = "All agents" }: { to?: string; label?: string }) => (
  <Link to={to} className="icon-btn back-btn" aria-label={label} title={label}><ArrowLeft /></Link>
);

export function Shell() {
  const me = useMe();
  const location = useLocation();
  const [nav, setNav] = useState(false);
  const [collapsed, setCollapsed] = useCollapsed();
  const focus = /^\/agents\/[^/]+/.test(location.pathname);
  useEffect(() => setNav(false), [location.pathname]);
  useEffect(() => {
    if (!nav) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") setNav(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [nav]);

  if (me.isPending) return <div className="page"><Skeleton /></div>;
  if (me.error) return <div className="page"><LoadError error={errorText(me.error)} retry={() => me.refetch()} /></div>;
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return (
    <NavContext value={() => setNav(true)}>
      <a className="skip" href="#main">Skip to content</a>
      <div className={cx("shell", collapsed && "shell-collapsed", focus && "shell-focus")}>
        {!focus && (
          <nav className={cx("side", nav && "side-open")} aria-label="Main">
            <Sidebar user={me.data} onClose={() => setNav(false)} collapsed={collapsed} onCollapse={() => setCollapsed(!collapsed)} />
          </nav>
        )}
        {nav && !focus && <button type="button" className="scrim" aria-label="Close navigation" onClick={() => setNav(false)} />}
        <main id="main" tabIndex={-1}><Outlet /></main>
      </div>
    </NavContext>
  );
}

/** The rail can fold to icons; the choice is kept on this device. */
export function useCollapsed(): [boolean, (v: boolean) => void] {
  const [collapsed, set] = useState(() => {
    try { return localStorage.getItem("openrag.rail") === "folded"; } catch { return false; }
  });
  const update = (v: boolean) => {
    set(v);
    try { localStorage.setItem("openrag.rail", v ? "folded" : "open"); } catch { /* storage blocked */ }
  };
  return [collapsed, update];
}

export const CollapseButton = ({ collapsed, onClick }: { collapsed: boolean; onClick: () => void }) => (
  <IconButton label={collapsed ? "Expand sidebar" : "Collapse sidebar"} className="collapse-toggle" onClick={onClick}>
    {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
  </IconButton>
);

function Sidebar({ user, onClose, collapsed, onCollapse }: { user: User; onClose: () => void; collapsed: boolean; onCollapse: () => void }) {
  const sessions = useSessions();
  const groups = useMemo(() => {
    const out = new Map<string, Session[]>();
    for (const s of sessions.data ?? []) {
      const group = ageGroup(s.updated_at);
      out.set(group, [...(out.get(group) ?? []), s]);
    }
    return [...out];
  }, [sessions.data]);
  return (
    <>
      <div className="side-top">
        <Link to="/" aria-label="OpenRAG, new chat"><Logo /></Link>
        <CollapseButton collapsed={collapsed} onClick={onCollapse} />
        <IconButton label="Close navigation" className="nav-toggle" onClick={onClose}><X /></IconButton>
      </div>
      <NavLink to="/" end className="side-link side-new" title="New chat"><span className="pict" aria-hidden><MessageSquarePlus /></span><span className="side-text">New chat</span></NavLink>
      <NavLink to="/agents" className="side-link" title="Agents"><span className="pict pict-agent" aria-hidden><Bot /></span><span className="side-text">Agents</span></NavLink>
      <NavLink to="/library" className="side-link" title="Library"><span className="pict" aria-hidden><Library /></span><span className="side-text">Library</span></NavLink>
      <div className="history">
        {sessions.isPending && <Skeleton lines={5} />}
        {sessions.error && <LoadError error={errorText(sessions.error)} retry={() => sessions.refetch()} />}
        {groups.map(([group, items]) => (
          <section key={group}>
            <h2>{group}</h2>
            <ul>{items.map((s) => <HistoryItem key={s.id} session={s} />)}</ul>
          </section>
        ))}
      </div>
      <UserMenu user={user} />
    </>
  );
}

function HistoryItem({ session }: { session: Session }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const toast = useToast();
  const to = session.agent_id ? `/agents/${session.agent_id}/chat/${session.id}` : `/c/${session.id}`;
  const remove = useAction(() => api("DELETE", `/api/sessions/${session.id}`), [["sessions"]]);
  return (
    <li className="history-item">
      <NavLink to={to} title={session.title}>
        {session.agent_id && <Bot aria-label="With an agent" />}
        <span>{session.title}</span>
      </NavLink>
      <Confirm
        trigger={<IconButton label={`Delete ${session.title}`}><Trash2 /></IconButton>}
        title="Delete this chat?"
        body="Its messages and documents are removed permanently."
        action="Delete chat"
        onConfirm={() => remove.mutate(undefined, {
          onSuccess: () => { if (pathname === to) navigate("/"); },
          onError: (e) => toast(errorText(e), "bad"),
        })}
      />
    </li>
  );
}

function UserMenu({ user }: { user: User }) {
  const navigate = useNavigate();
  const toast = useToast();
  const name = user.display_name || user.email;
  const signOut = async () => {
    try {
      await api("POST", "/api/auth/logout");
      resetTurns();
      queryClient.clear();
      navigate("/login");
    } catch (e) {
      toast(errorText(e), "bad");
    }
  };
  return (
    <Menu.Root>
      <Menu.Trigger className="user">
        <span className="avatar" aria-hidden>{name.charAt(0).toUpperCase()}</span>
        <span className="user-name">{name}</span>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="menu" side="top" align="start" sideOffset={6}>
          <Menu.Item className="menu-item" onSelect={() => navigate("/settings")}><Settings aria-hidden />Settings</Menu.Item>
          <Menu.Item className="menu-item" onSelect={() => void signOut()}><LogOut aria-hidden />Sign out</Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
