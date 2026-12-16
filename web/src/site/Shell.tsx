import { Menu, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { usePrefs } from "../lib/prefs";
import { Button, buttonClass, cx, PrefButtons } from "../lib/ui";
import { Logo } from "../lib/voice";
import { useData } from "../lib/data";

/** "Get access" goes to the owner's contact link once it is set in the admin hub. */
export function AccessLink({ className, children }: { className: string; children: ReactNode }) {
  const { site } = useData();
  return site.contact_url
    ? <a href={site.contact_url} target="_blank" rel="noreferrer" className={className}>{children}</a>
    : <Link to="/login" className={className}>{children}</Link>;
}

export function SiteShell({ children, title }: { children: ReactNode; title?: string }) {
  const { t } = usePrefs();
  const { site } = useData();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    document.title = title ? `${title} | ${site.name}` : `${site.name}: ${t("Khmer text to speech", "បម្លែងអត្ថបទខ្មែរជាសំឡេង")}`;
  }, [title, site.name, t]);

  const links = [
    { to: "/#features", label: t("Features", "មុខងារ") },
    { to: "/pricing", label: t("Pricing", "តម្លៃ") },
    { to: "/developers", label: t("Developers", "អ្នកអភិវឌ្ឍន៍") },
  ];
  const linkClass = (to: string) =>
    cx("flex min-h-11 items-center rounded-full px-4 text-[15px] font-semibold transition hover:text-ink",
      pathname === to ? "bg-well text-ink" : "text-muted");

  return (
    <div className="min-h-dvh">
      <header className="sticky top-3 z-40 mx-auto max-w-6xl px-3 sm:px-5">
        <div className="rounded-[1.75rem] bg-surface/95 px-3 py-2 shadow-[0_6px_30px_-12px_rgb(40_20_90/0.25)] backdrop-blur">
          <div className="flex items-center justify-between gap-3">
            <Link to="/" className="rounded-full px-2 py-1"><Logo name={site.name} /></Link>
            <nav aria-label={t("Main", "ម៉ឺនុយមេ")} className="hidden rail:flex">
              {links.map((l) => <NavLink key={l.to} to={l.to} className={linkClass(l.to)}>{l.label}</NavLink>)}
            </nav>
            <div className="flex items-center gap-1">
              <div className="hidden sm:block"><PrefButtons /></div>
              <Link to="/studio" className={buttonClass("primary")}>{t("Open studio", "បើកស្ទូឌីយោ")}</Link>
              <Button variant="ghost" size="icon" className="rail:hidden" aria-expanded={open}
                aria-label={t("Menu", "ម៉ឺនុយ")} onClick={() => setOpen(!open)}>{open ? <X /> : <Menu />}</Button>
            </div>
          </div>
          {open && (
            <nav aria-label={t("Menu", "ម៉ឺនុយ")} className="rise border-t pt-2 mt-2 rail:hidden">
              {links.map((l) => <Link key={l.to} to={l.to} onClick={() => setOpen(false)} className={linkClass(l.to)}>{l.label}</Link>)}
              <div className="py-1 sm:hidden"><PrefButtons /></div>
            </nav>
          )}
        </div>
      </header>
      <main>{children}</main>
      <footer className="mx-auto mt-24 max-w-6xl px-5 pb-10 sm:px-8">
        <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4 border-t pt-8 text-sm">
          <Logo name={site.name} />
          <nav className="flex flex-wrap gap-x-6 gap-y-2 font-semibold">
            {links.map((l) => <Link key={l.to} to={l.to} className="py-1 hover:text-ink">{l.label}</Link>)}
            {site.contact_url && <AccessLink className="py-1 hover:text-ink">{site.contact_label || t("Contact", "ទំនាក់ទំនង")}</AccessLink>}
          </nav>
        </div>
        <p className="mt-5 text-[13px] text-muted">
          {t("Speech is made with the open-source VoxCPM2 model (Apache 2.0).", "សំឡេងបង្កើតដោយម៉ូដែលកូដចំហ VoxCPM2 (Apache 2.0)។")}
        </p>
      </footer>
    </div>
  );
}
