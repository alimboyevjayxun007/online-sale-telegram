import type { Metadata, Viewport } from "next";
import "./site.css";
import { SiteProviders } from "@/components/site/SiteProviders";
import { SiteFooter, SiteHeader } from "@/components/site/Chrome";

export const metadata: Metadata = {
  title: { default: "Soft-tg-Market: Telegram Premium va Stars, Uzcard va Humo bilan", template: "%s · Soft-tg-Market" },
  description: "Telegram Premium va Stars'ni username bo'yicha sotib oling. Click yoki Payme orqali so'mda to'lov.",
};
export const viewport: Viewport = {
  width: "device-width", initialScale: 1,
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#e9eef4" }, { media: "(prefers-color-scheme: dark)", color: "#0f1826" }],
};

export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="uz" suppressHydrationWarning>
      <body>
        <SiteProviders>
          <div className="mx-auto flex min-h-dvh max-w-5xl flex-col px-4 sm:px-6">
            <SiteHeader />
            <main className="flex-1 pb-12">{children}</main>
            <SiteFooter />
          </div>
        </SiteProviders>
      </body>
    </html>
  );
}
