"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Intro } from "@/components/Intro";
import { api } from "@/lib/api";
import { messages } from "@/lib/i18n";
import styles from "./start.module.css";

export default function Start() {
  const t = messages();
  const router = useRouter();

  // Someone who is still logged in goes straight to Home.
  useEffect(() => {
    api("/auth/me").then(() => router.replace("/home"), () => undefined);
  }, [router]);

  return (
    <Intro>
      <div className={`${styles.entry} appear`}>
        <div>
          <h1 className={styles.headline}>{t.start.headline}</h1>
          <p className={styles.lead}>{t.start.lead}</p>
        </div>
        <div className={styles.buttons}>
          <Link href="/new" className="btn btn-main btn-large">{t.start.newUser}</Link>
          <Link href="/login" className="btn btn-outline btn-large">{t.start.logIn}</Link>
        </div>
      </div>
    </Intro>
  );
}
