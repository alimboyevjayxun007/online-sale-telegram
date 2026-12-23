"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { makeSiteT, SiteContext, type SiteLang } from "@/lib/site";

export function SiteProviders({ children }: { children: ReactNode }) {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1 } } }));
  const [lang, set] = useState<SiteLang>("uz");
  useEffect(() => {
    let saved: string | null = null;
    try { saved = localStorage.getItem("site_lang"); } catch { /* storage is blocked */ }
    const guess = saved ?? navigator.language.slice(0, 2);
    // the server always renders Uzbek; the choice lives in the browser
    if (guess === "ru" || guess === "en") set(guess);
  }, []);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  const value = useMemo(() => ({
    lang, t: makeSiteT(lang),
    setLang: (l: SiteLang) => { set(l); try { localStorage.setItem("site_lang", l); } catch { /* storage is blocked */ } },
  }), [lang]);
  return <QueryClientProvider client={qc}><SiteContext.Provider value={value}>{children}</SiteContext.Provider></QueryClientProvider>;
}
