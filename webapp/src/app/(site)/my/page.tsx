import type { Metadata } from "next";
import { MyOrders } from "@/components/site/OrderView";

export const metadata: Metadata = { title: "Buyurtmalarim", robots: { index: false } };

export default function Page() {
  return <MyOrders />;
}
