import { lazy, StrictMode, Suspense, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import "./index.css";
import { useLoad, type Catalog, type Site } from "./lib/api";
import { DataContext, emptyCatalog, emptySite } from "./lib/data";
import { PrefsProvider } from "./lib/prefs";
import { ToastProvider } from "./lib/ui";
import { Developers } from "./site/Developers";
import { Home } from "./site/Home";
import { Login } from "./site/Login";
import { Pricing } from "./site/Pricing";

const Studio = lazy(() => import("./studio/Studio"));

function ScrollReset() {
  const { pathname, hash } = useLocation();
  useEffect(() => {
    if (hash) document.querySelector(hash)?.scrollIntoView();
    else window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname, hash]);
  return null;
}

function App() {
  const site = useLoad<Site>("/api/site").data ?? emptySite;
  const catalog = useLoad<Catalog>("/api/catalog").data ?? emptyCatalog;
  return (
    <DataContext.Provider value={{ site, catalog }}>
      <ScrollReset />
      <Suspense fallback={null}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/pricing" element={<Pricing />} />
          <Route path="/developers" element={<Developers />} />
          <Route path="/login" element={<Login />} />
          <Route path="/studio/*" element={<Studio />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </DataContext.Provider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PrefsProvider>
      <ToastProvider>
        <BrowserRouter><App /></BrowserRouter>
      </ToastProvider>
    </PrefsProvider>
  </StrictMode>,
);
