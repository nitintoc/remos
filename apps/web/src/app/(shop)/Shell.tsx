"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { SessionContext } from "@/components/session";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type Me } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import styles from "./shell.module.css";

const NAV = [
  ["home", "/home"], ["assets", "/assets"], ["workflows", "/workflows"], ["agents", "/agents"],
  ["tools", "/tools"], ["connectors", "/connectors"], ["record", "/record"], ["ai", "/ai"],
  ["system", "/system"],
] as const;

/** The menu and the session check around every shop screen. */
export function Shell({ children }: { children: React.ReactNode }) {
  const t = messages();
  const router = useRouter();
  const path = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);

  const fetchMe = useCallback(() => {
    api<Me>("/auth/me").then(
      (data) => {
        setError("");
        setMe(data);
      },
      (err: unknown) => {
        if (err instanceof ApiError && err.status === 401) router.replace("/login");
        else setError(errorText(err instanceof ApiError ? err.code : "unknown"));
      },
    );
  }, [router]);

  useEffect(fetchMe, [fetchMe]);

  function retry() {
    setError("");
    fetchMe();
  }

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/");
  }

  if (!me) {
    return <div className={styles.solo}>{error ? <LoadError message={error} onRetry={retry} /> : <Loading />}</div>;
  }

  // System is for owners only (section 11.4).
  const items = NAV.filter(([key]) => key !== "system" || me.user.role === "owner");

  return (
    <SessionContext.Provider value={me}>
      <div className={styles.shell}>
        <nav aria-label={t.nav.label} className={styles.nav}>
          <div className={styles.top}>
            <div className="brand">{t.product}</div>
            <button type="button" className={`btn-link ${styles.menu}`} aria-expanded={open} aria-controls="nav-items"
              onClick={() => setOpen(!open)}>
              {t.nav.menu}
            </button>
          </div>
          <div id="nav-items" className={`${styles.items} ${open ? styles.open : ""}`}>
            {items.map(([key, href]) => (
              <Link key={key} href={href} className={styles.item} onClick={() => setOpen(false)} aria-current={path === href ? "page" : undefined}>
                {t.nav[key]}
              </Link>
            ))}
            <div className={styles.foot}>
              <div style={{ fontWeight: 500, overflowWrap: "anywhere" }}>{me.shop.name}</div>
              <button type="button" className={styles.logout} onClick={logout}>{t.common.logOut}</button>
            </div>
          </div>
        </nav>
        <main className={styles.main}>{children}</main>
      </div>
    </SessionContext.Provider>
  );
}
