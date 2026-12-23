import type { Metadata } from "next";
import { Contacts } from "@/components/site/Docs";

export const metadata: Metadata = { title: "Aloqa" };

export default function Page() {
  return <Contacts />;
}
