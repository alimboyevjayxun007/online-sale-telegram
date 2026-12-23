import type { Metadata } from "next";
import { Oferta } from "@/components/site/Docs";

export const metadata: Metadata = { title: "Ommaviy oferta" };

export default function Page() {
  return <Oferta />;
}
