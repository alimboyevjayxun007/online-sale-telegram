import type { Metadata } from "next";
import { OrderView } from "@/components/site/OrderView";

// the link itself is the key to the order: keep it out of search engines and Referer headers
export const metadata: Metadata = { title: "Buyurtma", robots: { index: false, follow: false }, referrer: "no-referrer" };

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  return <OrderView token={(await params).token} />;
}
