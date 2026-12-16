import { Check, ChevronDown, Copy, Languages, Loader2, Moon, Sun, X } from "lucide-react";
import {
  createContext, useCallback, useContext, useEffect, useRef, useState,
  type ButtonHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
} from "react";
import { usePrefs } from "./prefs";

const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
export { cx };

type Variant = "primary" | "soft" | "plain" | "ghost" | "danger";
type Size = "sm" | "md" | "lg" | "icon";
const variants: Record<Variant, string> = {
  primary: "bg-brand text-white hover:bg-brand-hover",
  soft: "bg-soft text-soft-ink hover:brightness-95 dark:hover:brightness-125",
  plain: "bg-surface text-ink border hover:bg-well",
  ghost: "text-body hover:bg-well hover:text-ink",
  danger: "bg-bad-soft text-bad hover:brightness-95 dark:hover:brightness-125",
};
const sizes: Record<Size, string> = {
  sm: "min-h-9 pointer-coarse:min-h-11 px-3.5 text-[13px] gap-1.5 [&_svg]:size-4",
  md: "min-h-11 px-5 text-sm gap-2 [&_svg]:size-4",
  lg: "min-h-13 px-7 text-base gap-2.5 [&_svg]:size-5",
  icon: "size-10 pointer-coarse:size-11 [&_svg]:size-[18px]",
};
export const buttonClass = (variant: Variant = "primary", size: Size = "md", extra = "") =>
  cx("inline-flex shrink-0 items-center justify-center rounded-full font-semibold transition disabled:opacity-50 [&_svg]:shrink-0",
    variants[variant], sizes[size], extra);

export function Button({ variant, size, busy, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; busy?: boolean }) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy} className={buttonClass(variant, size, className)}>
      {busy && <Loader2 className="animate-spin" />}
      {children}
    </button>
  );
}

export const Card = ({ className, children }: { className?: string; children: ReactNode }) => (
  <section className={cx("rounded-3xl bg-surface p-5 sm:p-6", className)}>{children}</section>
);

export const Label = ({ children, hint, htmlFor }: { children: ReactNode; hint?: ReactNode; htmlFor?: string }) => (
  <label htmlFor={htmlFor} className="mb-1.5 flex items-baseline justify-between gap-3 text-[13px] font-semibold text-ink">
    {children}
    {hint && <span className="font-medium text-muted">{hint}</span>}
  </label>
);

export const inputClass =
  "w-full min-h-11 rounded-xl border bg-surface px-3.5 py-2.5 text-[15px] text-ink placeholder:text-muted outline-none transition focus:border-brand focus:ring-4 focus:ring-brand/15 disabled:opacity-60";

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={cx("relative block", className)}>
      <select {...rest} className={cx(inputClass, "appearance-none pr-9")}>{children}</select>
      <ChevronDown aria-hidden className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
    </span>
  );
}

export function Segmented<T extends string>({ value, onChange, options, label }:
  { value: T; onChange: (v: T) => void; options: { id: T; label: ReactNode }[]; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex rounded-full bg-well p-1">
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={o.id === value} onClick={() => onChange(o.id)}
          className={cx("min-h-9 flex-1 whitespace-nowrap rounded-full px-3.5 text-[13px] font-semibold transition pointer-coarse:min-h-11",
            o.id === value ? "bg-surface text-ink shadow-sm" : "text-muted hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
      className={cx("relative h-7 w-12 shrink-0 rounded-full transition", checked ? "bg-brand" : "bg-muted/40")}>
      <span className={cx("absolute left-1 top-1 size-5 rounded-full bg-white transition", checked && "translate-x-5")} />
    </button>
  );
}

export const Badge = ({ tone = "quiet", children }: { tone?: "quiet" | "brand" | "ok" | "bad"; children: ReactNode }) => (
  <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold",
    { quiet: "bg-well text-body", brand: "bg-soft text-soft-ink", ok: "bg-ok-soft text-ok", bad: "bg-bad-soft text-bad" }[tone])}>
    {children}
  </span>
);

export const Notice = ({ tone = "brand", children }: { tone?: "brand" | "bad"; children: ReactNode }) => (
  <div role={tone === "bad" ? "alert" : undefined}
    className={cx("rise rounded-2xl px-4 py-3 text-sm", tone === "bad" ? "bg-bad-soft text-bad" : "bg-soft text-soft-ink")}>
    {children}
  </div>
);

export const Empty = ({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-col items-center rounded-3xl bg-surface px-6 py-14 text-center">
    <span className="mb-4 grid size-12 place-items-center rounded-2xl bg-soft text-soft-ink [&_svg]:size-6">{icon}</span>
    <h2 className="text-lg">{title}</h2>
    {children && <p className="mt-1.5 max-w-sm text-sm">{children}</p>}
    {action && <div className="mt-5">{action}</div>}
  </div>
);

export const PageTitle = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
    <div>
      <h1 className="text-[26px] leading-snug tracking-tight sm:text-3xl">{title}</h1>
      {children && <p className="mt-1 max-w-2xl text-[15px]">{children}</p>}
    </div>
    {action}
  </div>
);

/** Native <dialog>: focus trap, Escape and backdrop come from the browser. Bottom sheet on a phone. */
export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const { t } = usePrefs();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = before;
      dialog.close();
    };
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className={cx("m-0 mt-auto max-h-[90dvh] w-full max-w-none overflow-hidden rounded-t-3xl bg-surface text-body backdrop:bg-black/45 open:flex open:flex-col sm:m-auto sm:rounded-3xl",
        wide ? "sm:max-w-3xl" : "sm:max-w-lg")}>
      <div className="flex items-center justify-between gap-4 px-5 pb-2 pt-4 sm:px-6">
        <h2 className="text-lg">{title}</h2>
        <Button variant="ghost" size="icon" onClick={onClose} aria-label={t("Close", "បិទ")}><X /></Button>
      </div>
      <div className="overflow-y-auto px-5 pb-6 pt-1 sm:px-6">{children}</div>
    </dialog>
  );
}

const ToastCtx = createContext<(text: string, tone?: "ok" | "bad") => void>(() => undefined);
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string; tone: string } | null>(null);
  const timer = useRef(0);
  const show = useCallback((text: string, tone = "ok") => {
    setToast({ text, tone });
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setToast(null), 4000);
  }, []);
  return (
    <ToastCtx.Provider value={show}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-24 z-50 flex justify-center rail:bottom-8">
        {toast && (
          <div className={cx("rise rounded-full px-5 py-3 text-sm font-semibold shadow-lg",
            toast.tone === "bad" ? "bg-bad-soft text-bad" : "bg-ink text-canvas")}>{toast.text}</div>
        )}
      </div>
    </ToastCtx.Provider>
  );
}

export function CopyButton({ text, label }: { text: string; label?: string }) {
  const { t } = usePrefs();
  const toast = useToast();
  const [done, setDone] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1800);
    } catch {
      toast(t("Could not copy. Select the text and copy it yourself.", "ចម្លងមិនបាន។ សូមជ្រើសអត្ថបទ ហើយចម្លងដោយខ្លួនឯង។"), "bad");
    }
  };
  return (
    <Button variant="plain" size="sm" onClick={copy}>
      {done ? <Check /> : <Copy />}{done ? t("Copied", "បានចម្លង") : label ?? t("Copy", "ចម្លង")}
    </Button>
  );
}

export function Code({ children, title }: { children: string; title?: string }) {
  return (
    <div className="overflow-hidden rounded-2xl bg-well">
      <div className="flex items-center justify-between gap-3 px-4 pt-3 text-[13px] font-semibold text-muted">
        <span>{title}</span><CopyButton text={children} />
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-[13px] font-normal leading-relaxed text-ink"><code>{children}</code></pre>
    </div>
  );
}

export function PrefButtons({ language = true }: { language?: boolean }) {
  const { lang, setLang, dark, toggleTheme, t } = usePrefs();
  return (
    <div className="flex items-center">
      {language && (
        <Button variant="ghost" size="sm" onClick={() => setLang(lang === "km" ? "en" : "km")}
          aria-label={lang === "km" ? "Switch to English" : "ប្ដូរទៅភាសាខ្មែរ"}>
          <Languages />{lang === "km" ? "English" : "ខ្មែរ"}
        </Button>
      )}
      <Button variant="ghost" size="icon" onClick={toggleTheme}
        aria-label={dark ? t("Use light colours", "ប្រើពណ៌ភ្លឺ") : t("Use dark colours", "ប្រើពណ៌ងងឹត")}>
        {dark ? <Sun /> : <Moon />}
      </Button>
    </div>
  );
}
