"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { newKey } from "@/lib/api";
import { num } from "@/lib/format";
import { errorText, SiteError, useSite, web, type SiteCatalog } from "@/lib/site";

type Product = "premium" | "stars";
type Check = { state: "idle" | "bad" | "checking" | "ok" | "unverified" | "not_found" | "has_premium"; name?: string | null };
const clean = (v: string) => v.trim().replace(/^(https?:\/\/)?t\.me\//i, "").replace(/^@/, "").split(/[/?]/)[0];
const VALID = /^[A-Za-z][A-Za-z0-9_]{4,31}$/;
const field = "h-12 w-full rounded-lg border border-rule bg-field px-3.5 text-ink placeholder:text-muted";

function Option({ on, onSelect, name, children, testid }: { on: boolean; onSelect: () => void; name: string; children: React.ReactNode; testid?: string }) {
  return (
    <label className={`flex min-h-12 cursor-pointer items-center gap-3 rounded-lg border px-3.5 py-2.5 has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-accent/55 ${on ? "border-ink bg-sheet shadow-[inset_0_0_0_1px_var(--ink)]" : "border-rule bg-sheet/60 hover:border-muted"}`} data-testid={testid}>
      <input type="radio" name={name} checked={on} onChange={onSelect} className="sr-only" />
      {children}
    </label>
  );
}

function Step({ title, children }: { title: string; children: React.ReactNode }) {
  return <fieldset className="space-y-3"><legend className="mb-3 text-lg font-semibold">{title}</legend>{children}</fieldset>;
}

export function BuyForm() {
  const { t, lang, uzs } = useSite();
  const cat = useQuery({ queryKey: ["site-catalog"], queryFn: () => web<SiteCatalog>("/catalog"), refetchInterval: 120_000 });
  const [product, setProduct] = useState<Product>("premium");
  const [planPick, setPlan] = useState<number | null>(null);
  const [pkgPick, setPkg] = useState<number | null>(null); // 0 = custom amount
  const [custom, setCustom] = useState("");
  const [username, setUsername] = useState("");
  const [check, setCheck] = useState<Check>({ state: "idle" });
  const [methodPick, setMethod] = useState<"click" | "payme" | null>(null);
  const [promoOpen, setPromoOpen] = useState(false);
  const [promo, setPromo] = useState("");
  const [applied, setApplied] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const attempt = useRef<{ sig: string; key: string } | null>(null);

  const c = cat.data;
  const plan = c?.plans.find((p) => p.id === planPick) ?? c?.plans[0];
  const pkg = pkgPick ?? c?.star_packages.find((p) => p.popular)?.amount ?? c?.star_packages[0]?.amount ?? 0;
  const stars = pkg === 0 ? Number(custom) || 0 : pkg;
  const starsOk = Number.isInteger(stars) && stars >= 50 && stars <= (c?.stars_max ?? 0);
  const method = methodPick ?? (c?.methods.click ? "click" : c?.methods.payme ? "payme" : null);
  const user = clean(username);
  const item = product === "premium" ? { product, plan_id: plan?.id } : { product, stars_amount: stars };
  const itemOk = product === "premium" ? Boolean(plan) : starsOk;

  // the listed price is enough unless the amount is custom or a promo code is in play
  const needQuote = itemOk && (Boolean(applied) || (product === "stars" && pkg === 0));
  const quote = useQuery({
    queryKey: ["quote", item, applied], enabled: needQuote, retry: false, staleTime: 60_000,
    queryFn: async ({ signal }) => { await new Promise((r) => setTimeout(r, 300)); if (signal.aborted) throw new Error("aborted"); return web<{ price_uzs: number; full_price_uzs: number }>("/quote", { ...item, promo_code: applied || null }); },
  });
  const listed = product === "premium" ? plan?.price_uzs : c?.star_packages.find((p) => p.amount === stars && pkg !== 0)?.price_uzs;
  const price = !itemOk ? undefined : needQuote ? quote.data?.price_uzs : listed;
  const full = needQuote ? quote.data?.full_price_uzs : listed;
  const promoBad = Boolean(applied) && quote.isError;

  const months = plan?.months ?? 3;
  useEffect(() => {
    let stale = false;
    const run = setTimeout(async () => {
      if (!user) return setCheck({ state: "idle" });
      if (!VALID.test(user)) return setCheck({ state: "bad" });
      setCheck({ state: "checking" });
      try {
        const r = await web<{ found: boolean; name: string | null; can_receive: boolean; verified?: boolean }>("/resolve", { username: user, product, months });
        if (!stale) setCheck({ state: !r.found ? "not_found" : !r.can_receive ? "has_premium" : r.verified === false ? "unverified" : "ok", name: r.name });
      } catch { if (!stale) setCheck({ state: "unverified" }); }
    }, user && VALID.test(user) ? 500 : 900);
    return () => { stale = true; clearTimeout(run); };
  }, [user, product, months]);

  useEffect(() => { // back from the payment page: the browser may restore this page with the button still busy
    const reset = () => setBusy(false);
    window.addEventListener("pageshow", reset);
    return () => window.removeEventListener("pageshow", reset);
  }, []);

  const userOk = VALID.test(user) && !["not_found", "has_premium", "bad"].includes(check.state);
  const ready = itemOk && userOk && check.state !== "checking" && Boolean(method) && price !== undefined && !promoBad;

  const pay = async () => {
    if (!ready || busy) return;
    const body = { ...item, username: user, name: check.name ?? null, method, promo_code: applied || null, lang };
    const sig = JSON.stringify(body);
    if (attempt.current?.sig !== sig) attempt.current = { sig, key: newKey() };
    setBusy(true); setError("");
    try {
      const r = await web<{ token: string; pay_url: string }>("/orders", body, attempt.current.key);
      window.location.assign(r.pay_url);
    } catch (e) {
      setBusy(false); setError(errorText(t, e));
      if (e instanceof SiteError && e.code === "RECIPIENT_INVALID") setCheck({ state: "not_found" });
    }
  };

  if (cat.isError) return <Notice text={errorText(t, cat.error)} action={<button type="button" className="font-semibold underline underline-offset-4" onClick={() => cat.refetch()}>{t("retry")}</button>} />;
  if (c && !c.plans.length && !c.star_packages.length) return <Notice text={t("closed_price")} />;

  const note: Record<Check["state"], [string, string]> = {
    idle: [t("who_hint"), "text-muted"], bad: [t("bad_username"), "text-bad"], checking: [t("checking"), "text-muted"],
    ok: [check.name ? t("ok", { name: check.name }) : t("ok_plain"), "text-ok font-medium"], unverified: [t("unverified"), "text-warn"],
    not_found: [t("not_found"), "text-bad"], has_premium: [t("has_premium"), "text-bad"],
  };
  const what = product === "premium" ? `Telegram Premium, ${plan ? t("months", { n: plan.months }) : "…"}` : `Telegram Stars, ${starsOk ? num(stars) : "…"}`;
  const label = busy ? t("pay_wait") : !itemOk ? t("fill_amount") : !user ? t("fill_user") : price === undefined ? "…" : t("pay", { p: uzs(price) });

  return (
    <form className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_22rem] lg:gap-12" onSubmit={(e) => { e.preventDefault(); pay(); }}>
      <div className="space-y-9">
        <Step title={t("what")}>
          <div className="grid grid-cols-2 gap-2">
            {(["premium", "stars"] as Product[]).map((p) => <Option key={p} name="product" on={product === p} onSelect={() => setProduct(p)} testid={`product-${p}`}><span className="font-semibold">{t(p)}</span></Option>)}
          </div>
          {!c ? <div className="h-44 rounded-lg bg-sheet/60" aria-label={t("loading")} /> : product === "premium" ? (
            <div className="space-y-2">
              {c.plans.map((p) => (
                <Option key={p.id} name="plan" on={plan?.id === p.id} onSelect={() => setPlan(p.id)} testid={`site-plan-${p.months}`}>
                  <span className="flex-1"><span className="font-semibold">{t("months", { n: p.months })}</span><span className="num block text-sm text-muted">{t("per_month", { p: uzs(Math.round(p.price_uzs / p.months / 100) * 100) })}</span></span>
                  <span className="num font-semibold">{uzs(p.price_uzs)}</span>
                </Option>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {c.star_packages.map((p) => (
                <Option key={p.amount} name="pkg" on={pkg === p.amount} onSelect={() => setPkg(p.amount)} testid={`site-pkg-${p.amount}`}>
                  <span><span className="num font-semibold">{num(p.amount)}</span><span className="num block text-sm text-muted">{uzs(p.price_uzs)}</span></span>
                </Option>
              ))}
              <Option name="pkg" on={pkg === 0} onSelect={() => setPkg(0)} testid="site-pkg-custom"><span className="font-semibold">{t("other_amount")}</span></Option>
              {pkg === 0 && (
                <div className="col-span-full space-y-1.5">
                  <input inputMode="numeric" autoFocus className={`${field} num`} aria-label={t("other_amount")} value={custom} onChange={(e) => setCustom(e.target.value.replace(/\D/g, "").slice(0, 7))} data-testid="site-custom" />
                  <p className={`num text-sm ${custom && !starsOk ? "text-bad" : "text-muted"}`}>{t("amount_hint", { min: 50, max: num(c.stars_max) })}</p>
                </div>
              )}
            </div>
          )}
        </Step>

        <Step title={t("who")}>
          <label className="block space-y-1.5">
            <span className="text-sm font-medium">{t("username")}</span>
            <input className={field} value={username} onChange={(e) => setUsername(e.target.value)} placeholder="@username" autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="off" aria-describedby="who-note" aria-invalid={["bad", "not_found", "has_premium"].includes(check.state)} data-testid="site-username" />
          </label>
          <p id="who-note" role="status" className={`text-sm ${note[check.state][1]}`} data-testid="site-check">{note[check.state][0]}</p>
        </Step>

        <Step title={t("how_pay")}>
          {c && !method ? <p className="text-warn">{t("closed_pay")}</p> : (
            <div className="grid grid-cols-2 gap-2">
              {(["click", "payme"] as const).filter((m) => !c || c.methods[m]).map((m) => (
                <Option key={m} name="method" on={method === m} onSelect={() => setMethod(m)} testid={`site-method-${m}`}>
                  <span><span className="font-semibold">{m === "click" ? "Click" : "Payme"}</span><span className="block text-sm text-muted">Uzcard, Humo</span></span>
                </Option>
              ))}
            </div>
          )}
        </Step>
      </div>

      <aside className="lg:sticky lg:top-6" aria-label={t("receipt")}>
        <div className="receipt space-y-4 rounded-t-lg px-5 pt-5">
          <h2 className="font-semibold">{t("receipt")}</h2>
          <dl className="dash space-y-2 pt-4 text-[15px]">
            <div className="flex justify-between gap-4"><dt>{what}</dt><dd className="num shrink-0">{full !== undefined ? uzs(full) : "…"}</dd></div>
            <div className="flex justify-between gap-4 text-muted"><dt>{t("for")}</dt><dd className="min-w-0 truncate">{user ? `@${user}` : "…"}</dd></div>
            <div className="flex justify-between gap-4 text-muted"><dt>{t("method")}</dt><dd>{method === "click" ? "Click" : method === "payme" ? "Payme" : "…"}</dd></div>
            {full !== undefined && price !== undefined && price < full && <div className="flex justify-between gap-4 text-ok"><dt>{t("discount")}</dt><dd className="num">−{uzs(full - price)}</dd></div>}
          </dl>
          {promoOpen ? (
            <div className="space-y-1.5">
              <div className="flex gap-2">
                <input className={`${field} uppercase placeholder:normal-case`} autoFocus aria-label={t("promo")} placeholder={t("promo")} value={promo} maxLength={32} onChange={(e) => { setPromo(e.target.value); if (!e.target.value) setApplied(""); }} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setApplied(promo.trim()); } }} data-testid="site-promo" />
                <button type="button" className="h-12 shrink-0 rounded-lg border border-ink px-4 font-semibold disabled:opacity-50" disabled={!promo.trim() || !itemOk} onClick={() => setApplied(promo.trim())}>{t("apply")}</button>
              </div>
              {promoBad && <p className="text-sm text-bad" role="alert">{t("promo_bad")}</p>}
            </div>
          ) : <button type="button" className="block py-1.5 text-sm underline underline-offset-4" onClick={() => setPromoOpen(true)}>{t("promo_open")}</button>}
          <div className="dash flex items-baseline justify-between pt-4"><span className="font-semibold">{t("total")}</span><span className="num text-2xl font-bold" data-testid="site-total">{price !== undefined ? uzs(price) : "…"}</span></div>
          <button type="submit" disabled={!ready || busy} className="num min-h-13 w-full rounded-lg bg-accent px-4 text-lg font-semibold text-accent-ink disabled:bg-rule disabled:text-muted" data-testid="site-pay">{label}</button>
          {error && <p className="text-sm text-bad" role="alert" data-testid="site-error">{error}</p>}
          <p className="text-sm text-muted">{t("agree").split("{o}")[0]}<Link href="/oferta" className="underline underline-offset-2">{t("oferta")}</Link>{t("agree").split("{o}")[1]}</p>
        </div>
      </aside>
    </form>
  );
}

export function Notice({ text, action }: { text: string; action?: React.ReactNode }) {
  return <div className="space-y-3 rounded-lg bg-sheet p-6"><p>{text}</p>{action}</div>;
}
