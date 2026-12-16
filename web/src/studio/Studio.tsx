import { AudioLines, Clapperboard, Code2, FolderOpen, History as HistoryIcon, LogOut, Menu, Users } from "lucide-react";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, ApiError, errorText, useLoad, type SavedVoice, type Session } from "../lib/api";
import { usePrefs } from "../lib/prefs";
import { Button, cx, Modal, Notice, PrefButtons } from "../lib/ui";
import { Humming, Logo } from "../lib/voice";
import { useData } from "../lib/data";
import { ApiPage } from "./ApiPage";
import { HistoryPage } from "./HistoryPage";
import { Projects } from "./Projects";
import { Script } from "./Script";
import { Speech } from "./Speech";
import { Voices } from "./Voices";

type StudioData = { session: Session; voices: SavedVoice[]; reloadVoices: () => Promise<void> };
const Ctx = createContext<StudioData | null>(null);
export const useStudio = () => useContext(Ctx)!;

export default function Studio() {
  const { t } = usePrefs();
  const { pathname, search } = useLocation();
  const session = useLoad<Session>("/api/session");
  const voices = useLoad<{ voices: SavedVoice[] }>(session.data ? "/api/studio/voices" : null);

  if (session.error instanceof ApiError && session.error.status === 401)
    return <Navigate to={`/login?next=${encodeURIComponent(pathname + search)}`} replace />;
  if (session.error)
    return (
      <div className="mx-auto max-w-md space-y-4 px-5 pt-[20vh]">
        <Notice tone="bad">{errorText(session.error, t)}</Notice>
        <Button onClick={session.reload}>{t("Try again", "ព្យាយាមម្ដងទៀត")}</Button>
      </div>
    );
  if (!session.data) return <div className="grid min-h-dvh place-items-center"><Humming /></div>;

  return (
    <Ctx.Provider value={{ session: session.data, voices: voices.data?.voices ?? [], reloadVoices: voices.reload }}>
      <Frame>
        <Routes>
          <Route index element={<Speech />} />
          <Route path="script" element={<Script />} />
          <Route path="voices" element={<Voices />} />
          <Route path="projects" element={<Projects />} />
          <Route path="history" element={<HistoryPage />} />
          <Route path="api" element={<ApiPage />} />
          <Route path="*" element={<Navigate to="/studio" replace />} />
        </Routes>
      </Frame>
    </Ctx.Provider>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const { t } = usePrefs();
  const { site } = useData();
  const { session } = useStudio();
  const { pathname } = useLocation();
  const go = useNavigate();
  const [more, setMore] = useState(false);
  useEffect(() => setMore(false), [pathname]);

  const nav = [
    { to: "/studio", icon: <AudioLines />, label: t("Speech", "សំឡេង"), tab: true },
    { to: "/studio/script", icon: <Clapperboard />, label: t("Script", "រឿង"), tab: true },
    { to: "/studio/voices", icon: <Users />, label: t("Voices", "អ្នកនិយាយ"), tab: true },
    { to: "/studio/history", icon: <HistoryIcon />, label: t("History", "ប្រវត្តិ"), tab: true },
    { to: "/studio/projects", icon: <FolderOpen />, label: t("Projects", "គម្រោង") },
    { to: "/studio/api", icon: <Code2 />, label: t("API and usage", "API និងការប្រើ") },
  ];
  const here = nav.find((n) => n.to === pathname);
  useEffect(() => {
    document.title = `${here?.label ?? ""} | ${site.name}`;
  }, [here?.label, site.name]);

  const signOut = async () => {
    await api("/api/session", { method: "DELETE" }).catch(() => undefined);
    sessionStorage.clear();
    go("/login", { replace: true });
  };
  const row = ({ isActive }: { isActive: boolean }) =>
    cx("flex min-h-11 items-center gap-3 rounded-2xl px-3.5 text-[15px] font-semibold transition [&_svg]:size-5",
      isActive ? "bg-soft text-soft-ink" : "text-body hover:bg-well hover:text-ink");

  return (
    <div className="rail:grid rail:grid-cols-[15.5rem_1fr]">
      <aside className="sticky top-0 hidden h-dvh flex-col bg-surface p-4 rail:flex">
        <Link to="/" className="mb-7 px-2 pt-2"><Logo name={site.name} /></Link>
        <nav aria-label={t("Studio", "ស្ទូឌីយោ")} className="space-y-1">
          {nav.map((n) => <NavLink key={n.to} to={n.to} end className={row}>{n.icon}{n.label}</NavLink>)}
        </nav>
        <div className="mt-auto space-y-2">
          <PrefButtons />
          <div className="flex items-center justify-between gap-2 border-t pt-3 pl-2">
            <p className="min-w-0 truncate text-sm font-semibold text-ink">{session.open ? t("This computer", "កុំព្យូទ័រនេះ") : session.name}</p>
            {!session.open && <Button variant="ghost" size="icon" onClick={signOut} aria-label={t("Sign out", "ចាកចេញ")}><LogOut /></Button>}
          </div>
        </div>
      </aside>

      <header className="flex items-center justify-between bg-surface px-4 py-2 rail:hidden">
        <Link to="/"><Logo name={site.name} /></Link><PrefButtons />
      </header>

      <main className="mx-auto w-full min-w-0 max-w-6xl px-4 pb-32 pt-6 sm:px-6 rail:px-10 rail:pb-16 rail:pt-10">
        {site.test_mode && (
          <div className="mb-5"><Notice>{t("Test mode: audio is a tone, not a voice, until the voice engine is connected.", "របៀបសាកល្បង៖ អ្នកនឹងឮសំឡេងសញ្ញា មិនមែនសំឡេងមនុស្សទេ រហូតដល់ម៉ាស៊ីនសំឡេងត្រូវបានភ្ជាប់។")}</Notice></div>
        )}
        {children}
      </main>

      <nav aria-label={t("Studio", "ស្ទូឌីយោ")} className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t bg-surface pb-[env(safe-area-inset-bottom)] rail:hidden">
        {nav.filter((n) => n.tab).map((n) => (
          <NavLink key={n.to} to={n.to} end className={({ isActive }) => cx("flex min-h-16 flex-col items-center justify-center gap-1 text-[11px] font-semibold [&_svg]:size-5", isActive ? "text-soft-ink" : "text-muted")}>
            {n.icon}{n.label}
          </NavLink>
        ))}
        <button type="button" onClick={() => setMore(true)} className={cx("flex min-h-16 flex-col items-center justify-center gap-1 text-[11px] font-semibold", here && !here.tab ? "text-soft-ink" : "text-muted")}>
          <Menu className="size-5" />{t("More", "បន្ថែម")}
        </button>
      </nav>
      {more && (
        <Modal title={session.open ? t("More", "បន្ថែម") : session.name} onClose={() => setMore(false)}>
          <div className="space-y-1">
            {nav.filter((n) => !n.tab).map((n) => <NavLink key={n.to} to={n.to} className={row}>{n.icon}{n.label}</NavLink>)}
            {!session.open && <button type="button" onClick={signOut} className={cx(row({ isActive: false }), "w-full")}><LogOut />{t("Sign out", "ចាកចេញ")}</button>}
          </div>
        </Modal>
      )}
    </div>
  );
}
