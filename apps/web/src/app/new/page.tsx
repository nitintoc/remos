"use client";

import dynamic from "next/dynamic";
import { Loading } from "@/components/States";

// The flow restores answers from sessionStorage, which exists only in the browser.
const NewShopFlow = dynamic(() => import("./flow").then((m) => m.NewShopFlow), {
  ssr: false,
  loading: () => <Loading />,
});

export default function NewShop() {
  return <NewShopFlow />;
}
