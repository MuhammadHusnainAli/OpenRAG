import { Check, Copy, LoaderCircle, X } from "lucide-react";
import { AlertDialog, Dialog as RDialog, Tabs as RTabs } from "radix-ui";
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { cx } from "../lib";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "md" | "sm";
  busy?: boolean;
  ref?: React.Ref<HTMLButtonElement>;
};
export function Button({
  variant = "secondary", size = "md", busy, disabled, className, children, type = "button", ...rest
}: ButtonProps) {
  return (
    <button
      {...rest}
      type={type}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={cx("btn", `btn-${variant}`, size === "sm" && "btn-sm", className)}
    >
      {busy && <LoaderCircle className="spin" aria-hidden />}
      {children}
    </button>
  );
}

export function IconButton({
  label, className, children, ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; ref?: React.Ref<HTMLButtonElement> }) {
  return (
    <button type="button" {...rest} aria-label={label} title={label} className={cx("icon-btn", className)}>
      {children}
    </button>
  );
}

interface FieldProps { label: string; hint?: ReactNode; error?: string | null }
function Field({
  id, label, hint, error, children,
}: FieldProps & { id: string; children: ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {error ? (
        <p id={`${id}-note`} className="field-error" role="alert">{error}</p>
      ) : (
        hint && <p id={`${id}-note`} className="field-hint">{hint}</p>
      )}
    </div>
  );
}
const describe = (id: string, { hint, error }: FieldProps) => ({
  id,
  "aria-invalid": !!error || undefined,
  "aria-describedby": hint || error ? `${id}-note` : undefined,
});
export function TextField(props: FieldProps & InputHTMLAttributes<HTMLInputElement>) {
  const { label, hint, error, ...rest } = props;
  const id = useId();
  return (
    <Field id={id} label={label} hint={hint} error={error}>
      <input className="input" {...rest} {...describe(id, props)} />
    </Field>
  );
}
export function TextArea(props: FieldProps & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const { label, hint, error, ...rest } = props;
  const id = useId();
  return (
    <Field id={id} label={label} hint={hint} error={error}>
      <textarea className="input" {...rest} {...describe(id, props)} />
    </Field>
  );
}
export function Select(props: FieldProps & SelectHTMLAttributes<HTMLSelectElement>) {
  const { label, hint, error, children, ...rest } = props;
  const id = useId();
  return (
    <Field id={id} label={label} hint={hint} error={error}>
      <select className="input" {...rest} {...describe(id, props)}>{children}</select>
    </Field>
  );
}

export function Dialog({
  open, onOpenChange, title, description, children, wide,
}: {
  wide?: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="overlay" />
        <RDialog.Content className={cx("dialog", wide && "dialog-wide")} {...(description ? {} : { "aria-describedby": undefined })}>
          <div className="dialog-head">
            <RDialog.Title>{title}</RDialog.Title>
            <RDialog.Close asChild><IconButton label="Close"><X /></IconButton></RDialog.Close>
          </div>
          {description && <RDialog.Description className="muted">{description}</RDialog.Description>}
          {children}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

/** For actions that can't be undone. The confirm button names the action. */
export function Confirm({
  trigger, title, body, action, onConfirm,
}: { trigger: ReactNode; title: string; body: string; action: string; onConfirm: () => void }) {
  return (
    <AlertDialog.Root>
      <AlertDialog.Trigger asChild>{trigger}</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="overlay" />
        <AlertDialog.Content className="dialog">
          <AlertDialog.Title>{title}</AlertDialog.Title>
          <AlertDialog.Description className="muted">{body}</AlertDialog.Description>
          <div className="actions">
            <AlertDialog.Cancel asChild><Button>Cancel</Button></AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <Button variant="danger" onClick={onConfirm}>{action}</Button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

export function Tabs({
  value, onChange, tabs, label, children,
}: {
  value: string;
  onChange: (value: string) => void;
  tabs: { value: string; label: ReactNode }[];
  label: string;
  children: ReactNode;
}) {
  return (
    <RTabs.Root value={value} onValueChange={onChange} className="tabs">
      <RTabs.List className="tab-list" aria-label={label}>
        {tabs.map((t) => (
          <RTabs.Trigger key={t.value} value={t.value} className="tab">{t.label}</RTabs.Trigger>
        ))}
      </RTabs.List>
      {children}
    </RTabs.Root>
  );
}
export const TabPanel = ({ value, children }: { value: string; children: ReactNode }) => (
  <RTabs.Content value={value} className="tab-panel">{children}</RTabs.Content>
);

export function Badge({ tone = "neutral", children }: {
  tone?: "neutral" | "good" | "warn" | "bad"; children: ReactNode;
}) {
  return <span className={cx("badge", `badge-${tone}`)}>{children}</span>;
}

export function Notice({ tone = "bad", children, action }: {
  tone?: "bad" | "warn" | "good"; children: ReactNode; action?: ReactNode;
}) {
  return (
    <div className={cx("notice", `notice-${tone}`)} role={tone === "bad" ? "alert" : "status"}>
      <div>{children}</div>
      {action}
    </div>
  );
}

export const LoadError = ({ error, retry }: { error: string; retry: () => void }) => (
  <Notice action={<Button size="sm" onClick={retry}>Try again</Button>}>{error}</Notice>
);

export const Skeleton = ({ lines = 3 }: { lines?: number }) => (
  <div className="skeleton" role="status" aria-label="Loading">
    {Array.from({ length: lines }, (_, i) => <span key={i} />)}
  </div>
);

export function Empty({ title, children, action }: {
  title: string; children?: ReactNode; action?: ReactNode;
}) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const toast = useToast();
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      toast("Copying is blocked by your browser. Select the text instead.", "bad");
    }
  };
  return (
    <Button variant="ghost" size="sm" onClick={copy}>
      {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      {copied ? "Copied" : label}
    </Button>
  );
}

interface ToastItem { id: number; text: string; tone: "good" | "bad" }
const ToastContext = createContext<(text: string, tone?: ToastItem["tone"]) => void>(() => undefined);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(0);
  const timers = useRef(new Set<ReturnType<typeof setTimeout>>());
  useEffect(() => {
    const pending = timers.current;
    return () => pending.forEach(clearTimeout);
  }, []);
  const show = useCallback((text: string, tone: ToastItem["tone"] = "good") => {
    const id = next.current++;
    setItems((all) => [...all.slice(-2), { id, text, tone }]);
    const timer = setTimeout(() => {
      timers.current.delete(timer);
      setItems((all) => all.filter((t) => t.id !== id));
    }, tone === "bad" ? 7000 : 3500);
    timers.current.add(timer);
  }, []);
  return (
    <ToastContext value={show}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={cx("toast", t.tone === "bad" && "toast-bad")}>
            <span>{t.text}</span>
            <IconButton label="Dismiss" onClick={() => setItems((all) => all.filter((x) => x.id !== t.id))}>
              <X />
            </IconButton>
          </div>
        ))}
      </div>
    </ToastContext>
  );
}
