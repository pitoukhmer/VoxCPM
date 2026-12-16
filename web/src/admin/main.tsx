import { Activity, KeyRound, ScrollText, Settings, TerminalSquare, Users } from "lucide-react";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import { PrefsProvider } from "../lib/prefs";
import { cx, PrefButtons, ToastProvider } from "../lib/ui";
import { Logo } from "../lib/voice";
import { Customers } from "./Customers";
import { Logs } from "./Logs";
import { Services } from "./Services";
import { Tester } from "./Tester";
import { VoicesAdmin } from "./VoicesAdmin";
import { Website } from "./Website";

const pages = [
  { id: "services", label: "Services", icon: <Activity />, view: <Services /> },
  { id: "customers", label: "Customers", icon: <KeyRound />, view: <Customers /> },
  { id: "voices", label: "Voices", icon: <Users />, view: <VoicesAdmin /> },
  { id: "website", label: "Website", icon: <Settings />, view: <Website /> },
  { id: "api", label: "API test", icon: <TerminalSquare />, view: <Tester /> },
  { id: "logs", label: "Logs", icon: <ScrollText />, view: <Logs /> },
];

function Admin() {
  const [hash, setHash] = useState(location.hash.slice(1));
  useEffect(() => {
    const on = () => { setHash(location.hash.slice(1)); window.scrollTo(0, 0); };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  const page = pages.find((p) => p.id === hash) ?? pages[0];
  useEffect(() => { document.title = `${page.label} | Koda Voice admin`; }, [page]);

  const links = pages.map((p) => (
    <a key={p.id} href={`#${p.id}`} aria-current={p === page ? "page" : undefined}
      className={cx("flex min-h-11 shrink-0 items-center gap-3 rounded-2xl px-3.5 text-[15px] font-semibold transition [&_svg]:size-5",
        p === page ? "bg-soft text-soft-ink" : "text-body hover:bg-well hover:text-ink")}>
      {p.icon}{p.label}
    </a>
  ));
  return (
    <div className="rail:grid rail:grid-cols-[15.5rem_1fr]">
      <header className="bg-surface p-3 rail:sticky rail:top-0 rail:flex rail:h-dvh rail:flex-col rail:p-4">
        <div className="flex items-center justify-between px-2 py-1 rail:mb-7 rail:pt-2"><Logo name="Koda Voice admin" /><div className="rail:hidden"><PrefButtons language={false} /></div></div>
        <nav aria-label="Admin" className="mt-2 flex gap-1 overflow-x-auto [scrollbar-width:none] rail:mt-0 rail:flex-col">{links}</nav>
        <div className="mt-auto hidden rail:block"><PrefButtons language={false} /></div>
      </header>
      <main className="mx-auto w-full min-w-0 max-w-6xl px-4 pb-16 pt-6 sm:px-6 rail:px-10 rail:pt-10">{page.view}</main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode><PrefsProvider only="en"><ToastProvider><Admin /></ToastProvider></PrefsProvider></StrictMode>,
);
