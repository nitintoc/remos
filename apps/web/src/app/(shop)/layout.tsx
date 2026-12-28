import { Suspense } from "react";
import { Loading } from "@/components/States";
import { Shell } from "./Shell";
import styles from "./shell.module.css";

// The menu marks the page that is open, from the address. On pages with an id (a run, a review)
// the address is known only per request, so the build prerenders the same Loading state the
// shell shows while it checks the session (Next.js "blocking-prerender-client-hook").
export default function ShopLayout({ children }: LayoutProps<"/">) {
  return (
    <Suspense fallback={<div className={styles.solo}><Loading /></div>}>
      <Shell>{children}</Shell>
    </Suspense>
  );
}
