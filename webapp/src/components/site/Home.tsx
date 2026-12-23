"use client";
import { useSite } from "@/lib/site";
import { BuyForm } from "./BuyForm";

export function Home() {
  const { t } = useSite();
  return (
    <div className="space-y-14">
      <div className="space-y-7 pt-3">
        <div><h1 className="text-3xl font-bold tracking-tight text-balance sm:text-4xl">{t("title")}</h1><p className="mt-2 max-w-prose text-muted">{t("lead")}</p></div>
        <BuyForm />
      </div>
      <section className="max-w-prose space-y-3">
        <h2 className="text-xl font-semibold">{t("how")}</h2>
        {["h1", "h2", "h3"].map((k) => <p key={k}>{t(k)}</p>)}
      </section>
      <section className="max-w-prose">
        <h2 className="mb-2 text-xl font-semibold">{t("faq")}</h2>
        {[1, 2, 3, 4].map((n) => (
          <details key={n} className="border-t border-rule last:border-b">
            <summary className="cursor-pointer py-3.5 font-medium">{t(`q${n}`)}</summary>
            <p className="pb-4 text-muted">{t(`a${n}`)}</p>
          </details>
        ))}
      </section>
    </div>
  );
}
