"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { num, when } from "@/lib/format";
import { errorText, SiteError, useSite, web, type SiteOrder, type T } from "@/lib/site";
import { Notice } from "./BuyForm";
import { useInfo } from "./Chrome";

const FINAL = ["completed", "refunded", "expired", "cancelled"];
const TONE: Record<string, string> = { completed: "text-ok", refunded: "text-ok", failed: "text-bad", needs_review: "text-warn", refund_pending: "text-warn", awaiting_payment: "text-warn" };
export const itemName = (t: T, o: SiteOrder) => o.product === "premium" ? `Telegram Premium, ${t("months", { n: o.months ?? 0 })}` : `Telegram Stars, ${num(o.stars ?? 0)}`;

export function OrderView({ token }: { token: string }) {
  const { t, uzs } = useSite();
  const support = useInfo().data?.support_username;
  const q = useQuery({
    queryKey: ["site-order", token], queryFn: () => web<SiteOrder>(`/orders/${encodeURIComponent(token)}`),
    refetchInterval: (s) => (s.state.data && FINAL.includes(s.state.data.status) ? false : 4000),
    retry: (n, e) => n < 2 && !(e instanceof SiteError && e.status === 404),
  });
  if (q.isError && !q.data) return <Notice text={q.error instanceof SiteError && q.error.status === 404 ? t("no_order") : errorText(t, q.error)} action={<Link href="/" className="font-semibold underline underline-offset-4">{t("again")}</Link>} />;
  if (!q.data) return <p className="py-10 text-muted">{t("loading")}</p>;
  const o = q.data;
  const secondary = "inline-flex h-12 items-center rounded-lg border border-ink px-4 font-semibold";
  return (
    <div className="grid items-start gap-8 pt-3 lg:grid-cols-[22rem_minmax(0,1fr)] lg:gap-12">
      <div className="receipt space-y-4 rounded-t-lg px-5 pt-5">
        <h1 className="font-semibold">{t("order", { id: o.public_id })}</h1>
        <dl className="dash space-y-2 pt-4 text-[15px]">
          <div className="flex justify-between gap-4"><dt>{itemName(t, o)}</dt><dd className="num shrink-0">{uzs(o.amount_uzs)}</dd></div>
          <div className="flex justify-between gap-4 text-muted"><dt>{t("for")}</dt><dd className="min-w-0 truncate">@{o.username}</dd></div>
          <div className="flex justify-between gap-4 text-muted"><dt>{t("method")}</dt><dd>{o.method === "click" ? "Click" : "Payme"}</dd></div>
        </dl>
        <p className="dash num pt-4 text-sm text-muted">{when(o.created_at)}</p>
      </div>
      <div className="space-y-5">
        <div role="status" aria-live="polite">
          <p className={`text-3xl font-bold tracking-tight ${TONE[o.status] ?? ""}`} data-testid="site-status">{t(`st_${o.status}`)}</p>
          <p className="mt-2 max-w-prose">{t(`d_${o.status}`)}</p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          {o.pay_url && <a href={o.pay_url} className="inline-flex h-12 items-center rounded-lg bg-accent px-5 font-semibold text-accent-ink" data-testid="site-pay-now">{t("pay_now")}</a>}
          {o.follow_url && !FINAL.includes(o.status) && <a href={o.follow_url} target="_blank" rel="noopener" className={secondary}>{t("follow")}</a>}
          {o.receipt_url && <a href={o.receipt_url} target="_blank" rel="noopener noreferrer" className={secondary}>{t("fiscal")}</a>}
          {FINAL.includes(o.status) && <Link href="/" className={secondary}>{t("again")}</Link>}
          {support && <a href={`https://t.me/${support}`} target="_blank" rel="noopener" className={secondary}>{t("support")}</a>}
        </div>
        <p className="max-w-prose text-sm text-muted">{t("keep_link")}</p>
      </div>
    </div>
  );
}

export function MyOrders() {
  const { t, uzs } = useSite();
  const q = useQuery({ queryKey: ["site-my"], queryFn: () => web<{ items: SiteOrder[] }>("/orders") });
  return (
    <div className="max-w-2xl space-y-5 pt-3">
      <div><h1 className="text-3xl font-bold tracking-tight">{t("nav_my")}</h1><p className="mt-1 text-muted">{t("my_note")}</p></div>
      {q.isError ? <Notice text={errorText(t, q.error)} /> : !q.data ? <p className="text-muted">{t("loading")}</p> : q.data.items.length === 0 ? (
        <Notice text={t("my_empty")} action={<Link href="/" className="font-semibold underline underline-offset-4">{t("again")}</Link>} />
      ) : (
        <ul className="divide-y divide-rule rounded-lg bg-sheet">
          {q.data.items.map((o) => (
            <li key={o.token}><Link href={`/order/${o.token}`} className="flex items-center justify-between gap-4 px-4 py-3.5 hover:underline">
              <span className="min-w-0"><span className="block truncate font-medium">{itemName(t, o)}</span><span className="block truncate text-sm text-muted">@{o.username} · {o.public_id}</span></span>
              <span className="shrink-0 text-right"><span className="num block">{uzs(o.amount_uzs)}</span><span className={`block text-sm ${TONE[o.status] ?? "text-muted"}`}>{t(`st_${o.status}`)}</span></span>
            </Link></li>
          ))}
        </ul>
      )}
    </div>
  );
}
