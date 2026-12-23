"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSite, web, type SiteInfo, type SiteLang } from "@/lib/site";

export const useInfo = () => useQuery({ queryKey: ["info"], queryFn: () => web<SiteInfo>("/info"), staleTime: 300_000 });

export function SiteHeader() {
  const { t, lang, setLang } = useSite();
  return (
    <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-5">
      <Link href="/" className="text-lg font-bold tracking-tight">Soft-tg-Market</Link>
      <div className="flex items-center gap-5 text-sm max-sm:w-full max-sm:justify-between">
        <Link href="/my" className="underline-offset-4 hover:underline">{t("nav_my")}</Link>
        <div className="flex" role="group" aria-label="Til · Язык · Language">
          {(["uz", "ru", "en"] as SiteLang[]).map((l) => (
            <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l} data-testid={`lang-${l}`}
              className={`h-11 min-w-10 px-2 uppercase ${lang === l ? "font-bold" : "text-muted hover:text-ink"}`}>{l}</button>
          ))}
        </div>
      </div>
    </header>
  );
}

export function SiteFooter() {
  const { t } = useSite();
  const seller = useInfo().data?.seller;
  return (
    <footer className="space-y-3 border-t border-rule py-6 text-sm text-muted">
      <nav className="flex flex-wrap gap-x-5 gap-y-2">
        {[["/oferta", t("offer")], ["/privacy", t("privacy")], ["/contacts", t("contacts")]].map(([href, label]) => (
          <Link key={href} href={href} className="text-ink underline-offset-4 hover:underline">{label}</Link>
        ))}
      </nav>
      {seller?.name && <p>{seller.name}{seller.inn && ` · ${t("inn")} ${seller.inn}`}{seller.phone && ` · ${seller.phone}`}</p>}
      <p>{t("disclaimer")}</p>
    </footer>
  );
}
