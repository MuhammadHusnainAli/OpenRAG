import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { queryClient, useConfig, useMe } from "../api/queries";
import type { User } from "../api/types";
import { errorText } from "../lib";
import { Button, Notice, TextField } from "../ui";
import { Logo } from "../ui/Logo";

const PROVIDERS: Record<string, string> = { google: "Google", microsoft: "Microsoft", github: "GitHub" };
const MIN_PASSWORD = 12;

function Frame({ title, children, footer }: { title: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <main className="auth">
      <div className="auth-form">
        <Logo />
        <h1>{title}</h1>
        {children}
        {footer && <p className="auth-foot">{footer}</p>}
      </div>
      <Specimen />
    </main>
  );
}

/** The product's one idea, shown instead of described. */
function Specimen() {
  return (
    <figure className="specimen" aria-label="Example: an answer linked to the passage it came from">
      <div className="specimen-answer">
        <p className="specimen-q">Can I carry unused leave into next year?</p>
        <p>
          Yes, up to five days, if your manager approves it before{" "}
          <span className="nobr">15 December <span className="cite cite-active">1</span>.</span> Anything above that expires on{" "}
          <span className="nobr">31 March <span className="cite">2</span>.</span>
        </p>
      </div>
      <blockquote className="specimen-doc">
        <p>
          4.3 Employees are expected to take their leave within the calendar year.{" "}
          <mark>Up to five days may be carried over with written approval from the line manager, requested no later than 15 December.</mark>{" "}
          Carried-over days are used first.
        </p>
      </blockquote>
      <figcaption>Example. Each answer points to the sentence it came from, so you can check it.</figcaption>
    </figure>
  );
}

function useSubmit(run: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try { await run(); } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return { busy, error, submit };
}

function Providers() {
  const providers = useConfig().data?.oauth_providers ?? [];
  if (!providers.length) return null;
  return (
    <div className="providers">
      {providers.map((p) => (
        <a key={p} className="btn btn-secondary" href={`/api/auth/${p}/start`}>Continue with {PROVIDERS[p] ?? p}</a>
      ))}
      <span className="or">or use your email</span>
    </div>
  );
}

export function LoginPage() {
  const me = useMe();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, submit } = useSubmit(async () => {
    await api<User>("POST", "/api/auth/login", { email, password });
    // sign-in succeeds before the address is verified; every other call then says 403
    const user = await api<User>("GET", "/api/me");
    queryClient.setQueryData(["me"], user);
    navigate(from, { replace: true });
  });
  if (me.data) return <Navigate to={from} replace />;
  const unverified = error instanceof ApiError && error.status === 403;
  return (
    <Frame title="Sign in" footer={<>No account yet? <Link to="/register">Create one</Link></>}>
      <Providers />
      <form onSubmit={submit}>
        {unverified ? <Resend email={email} /> : error != null && <Notice>{errorText(error)}</Notice>}
        <TextField label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        <TextField label="Password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        <Button type="submit" variant="primary" busy={busy}>Sign in</Button>
        <Link to="/forgot-password">Forgot your password?</Link>
      </form>
    </Frame>
  );
}

function Resend({ email }: { email: string }) {
  const [state, setState] = useState<"idle" | "sent" | "failed">("idle");
  const resend = () =>
    api("POST", "/api/auth/verify/resend", { email }).then(() => setState("sent"), () => setState("failed"));
  if (state === "sent") return <Notice tone="good">We sent a new link to {email}.</Notice>;
  return (
    <Notice tone="warn" action={<Button size="sm" onClick={resend}>Send a new link</Button>}>
      {state === "failed" ? "The link couldn't be sent. Wait a minute and try again." : "Confirm your email first. We sent you a link when you signed up."}
    </Notice>
  );
}

export function RegisterPage() {
  const invite = useSearchParams()[0].get("invite");
  const config = useConfig().data;
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, submit } = useSubmit(async () => {
    await api("POST", "/api/auth/register", { email, password, display_name: name.trim() || null, invite_token: invite });
    if (config?.email_verification !== false) return setSent(true);
    await api("POST", "/api/auth/login", { email, password });
    await queryClient.invalidateQueries({ queryKey: ["me"] });
    navigate("/", { replace: true });
  });
  if (sent) {
    return (
      <Frame title="Check your email" footer={<Link to="/login">Back to sign in</Link>}>
        <p>If {email} is new here, a confirmation link is on its way. It works for 24 hours.</p>
      </Frame>
    );
  }
  return (
    <Frame title={invite ? "Join your company" : "Create your account"} footer={<>Already have one? <Link to="/login">Sign in</Link></>}>
      <Providers />
      <form onSubmit={submit}>
        {error != null && <Notice>{errorText(error)}</Notice>}
        {invite && <p className="muted">Use the email address the invitation was sent to.</p>}
        <TextField label="Name" autoComplete="name" maxLength={120} autoFocus value={name} onChange={(e) => setName(e.target.value)} />
        <TextField label="Email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <TextField label="Password" type="password" autoComplete="new-password" required minLength={MIN_PASSWORD} maxLength={128}
          hint={`At least ${MIN_PASSWORD} characters.`} value={password} onChange={(e) => setPassword(e.target.value)} />
        <Button type="submit" variant="primary" busy={busy}>Create account</Button>
      </form>
    </Frame>
  );
}

export function ForgotPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, submit } = useSubmit(async () => {
    await api("POST", "/api/auth/password-reset/request", { email });
    setSent(true);
  });
  return (
    <Frame title="Reset your password" footer={<Link to="/login">Back to sign in</Link>}>
      {sent ? <p>If {email} has an account, a reset link is on its way. It works for one hour.</p> : (
        <form onSubmit={submit}>
          {error != null && <Notice>{errorText(error)}</Notice>}
          <TextField label="Email" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          <Button type="submit" variant="primary" busy={busy}>Send reset link</Button>
        </form>
      )}
    </Frame>
  );
}

export function ResetPage() {
  const token = useSearchParams()[0].get("token") ?? "";
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, submit } = useSubmit(async () => {
    await api("POST", "/api/auth/password-reset/confirm", { token, new_password: password });
    setDone(true);
  });
  return (
    <Frame title="Choose a new password" footer={<Link to="/login">Go to sign in</Link>}>
      {done ? <Notice tone="good">Your password is changed. Sign in with the new one.</Notice> : (
        <form onSubmit={submit}>
          {error != null && <Notice>{errorText(error)}</Notice>}
          <TextField label="New password" type="password" autoComplete="new-password" required autoFocus minLength={MIN_PASSWORD} maxLength={128}
            hint={`At least ${MIN_PASSWORD} characters. You'll be signed out everywhere else.`} value={password} onChange={(e) => setPassword(e.target.value)} />
          <Button type="submit" variant="primary" busy={busy} disabled={!token}>Change password</Button>
        </form>
      )}
    </Frame>
  );
}

export function VerifyPage() {
  const token = useSearchParams()[0].get("token") ?? "";
  const [state, setState] = useState<"busy" | "done" | "failed">("busy");
  const started = useRef(false); // the link is single-use: never send it twice
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    api("GET", `/api/auth/verify?token=${encodeURIComponent(token)}`).then(() => setState("done"), () => setState("failed"));
  }, [token]);
  return (
    <Frame title="Confirm your email" footer={<Link to="/login">Go to sign in</Link>}>
      {state === "busy" && <p role="status">Confirming your address.</p>}
      {state === "done" && <Notice tone="good">Your email is confirmed. You can sign in now.</Notice>}
      {state === "failed" && <Notice>This link has expired or was already used. Sign in to get a new one.</Notice>}
    </Frame>
  );
}
