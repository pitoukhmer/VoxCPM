import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Lang = "en" | "km";
type Theme = "system" | "light" | "dark";
type Saved = { lang: Lang; theme: Theme };

const KEY = "koda-voice-prefs";

function load(): Saved {
  let saved: Partial<Saved> = {};
  try {
    saved = JSON.parse(localStorage.getItem(KEY) || "{}");
  } catch {
    /* private mode: use defaults */
  }
  const lang = saved.lang ?? (navigator.language.toLowerCase().startsWith("km") ? "km" : "en");
  return { lang, theme: saved.theme ?? "system" };
}

type Prefs = {
  lang: Lang;
  dark: boolean;
  setLang: (l: Lang) => void;
  toggleTheme: () => void;
  /** Both languages sit side by side, so a wording change never misses one. */
  t: (en: string, km: string) => string;
};

const Ctx = createContext<Prefs | null>(null);

export function PrefsProvider({ children, only }: { children: ReactNode; only?: Lang }) {
  const [saved, setSaved] = useState(load);
  const [systemDark, setSystemDark] = useState(() => matchMedia("(prefers-color-scheme: dark)").matches);
  const lang = only ?? saved.lang;
  const dark = saved.theme === "dark" || (saved.theme === "system" && systemDark);

  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const on = () => setSystemDark(media.matches);
    media.addEventListener("change", on);
    return () => media.removeEventListener("change", on);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    document.documentElement.lang = lang;
  }, [dark, lang]);

  const value = useMemo<Prefs>(() => {
    const save = (next: Saved) => {
      setSaved(next);
      try {
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        /* not saved in private mode */
      }
    };
    return {
      lang,
      dark,
      setLang: (l) => save({ ...saved, lang: l }),
      toggleTheme: () => save({ ...saved, theme: dark ? "light" : "dark" }),
      t: (en, km) => (lang === "km" ? km : en),
    };
  }, [lang, dark, saved]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function usePrefs() {
  const v = useContext(Ctx);
  if (!v) throw new Error("PrefsProvider is missing");
  return v;
}
