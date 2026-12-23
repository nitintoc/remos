"use client";

import { useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type Asset } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { FIELDS, type Kind } from "./fields";
import { formatValue, when } from "./format";
import styles from "./assets.module.css";

export function HistoryPanel({ asset, machines, onClose }: { asset: Asset; machines: Asset[]; onClose: () => void }) {
  const t = messages();
  const [items, setItems] = useState<Asset[] | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    api<{ items: Asset[] }>(`/assets/${asset.lineage_id}/history`).then(
      (r) => live && setItems(r.items),
      (err: unknown) => live && setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
    return () => {
      live = false;
    };
  }, [asset.lineage_id, attempt]);

  const kind = asset.kind as Kind;
  return (
    <section className={`panel appear ${styles.form}`} aria-label={t.assets.historyTitle(asset.name)}>
      <div className={styles.row} style={{ justifyContent: "space-between" }}>
        <h3 className={styles.formTitle}>{t.assets.historyTitle(asset.name)}</h3>
        <button type="button" className="btn btn-outline" onClick={onClose}>{t.assets.close}</button>
      </div>
      {error ? (
        <LoadError message={error} onRetry={() => { setError(""); setAttempt((n) => n + 1); }} />
      ) : !items ? (
        <Loading />
      ) : (
        <ol className={`${styles.history} appear-list`}>
          {items.map((rev, i) => (
            <li key={rev.id} className={styles.revision}>
              <div className={styles.row}>
                <strong>{t.assets.revision(rev.revision)}</strong>
                {i === 0 && <span className={styles.badge}>{t.assets.current}</span>}
                {rev.archived && <span className={styles.badge}>{t.assets.fields.archived}</span>}
                <span className="quiet">{t.assets.by(rev.created_by.name || rev.created_by.type, when(rev.created_at))}</span>
              </div>
              <dl className={styles.values}>
                <div><dt>{kind === "labour_rate" ? t.assets.labourRoleName : t.assets.fields.name}</dt><dd>{rev.name}</dd></div>
                {FIELDS[kind]?.map((f) => (
                  <div key={f.key}>
                    <dt>{t.assets.fields[f.key]}</dt>
                    <dd>{formatValue(rev.data[f.key], f.type, machines)}</dd>
                  </div>
                ))}
              </dl>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
