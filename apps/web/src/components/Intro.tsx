"use client";

import type { ReactNode } from "react";
import { Blob } from "@/components/Blob";
import { messages } from "@/lib/i18n";
import styles from "./Intro.module.css";

// Layout of the screens before login: name, content on the left, blob on the right.
export function Intro({ children, energy = 0.4, kick = 0 }: { children: ReactNode; energy?: number; kick?: number }) {
  const t = messages();
  return (
    <div className={styles.page}>
      <div className="brand">{t.product}</div>
      <div className={styles.body}>
        <main className={styles.main}>{children}</main>
        <div className={styles.blob}>
          <Blob size={640} energy={energy} kick={kick} />
        </div>
      </div>
    </div>
  );
}
