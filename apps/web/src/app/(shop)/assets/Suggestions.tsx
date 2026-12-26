"use client";

import { useEffect, useState } from "react";
import { ApiError, api } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import styles from "./assets.module.css";

/** One fact found in a document, waiting for a person (GET /api/suggestions, M2 step 7.4). */
type Suggestion = {
  id: string;
  target: { kind: string; name: string; lineage_id: string | null; new: boolean };
  field: string;
  value: unknown;
  before: unknown;
  page: number;
  to_page: number | null;
  quote: string;
  document: { file_id: string | null; name: string; only_start_checked: boolean };
};

function shown(value: unknown): string {
  return value === null || value === undefined || value === "" ? messages().common.missing : String(value);
}

/** "Found in your documents": nothing changes until someone accepts. */
export function FoundInDocuments({ version, onChanged }: { version: number; onChanged: () => void }) {
  const t = messages();
  const f = t.found;
  const [items, setItems] = useState<Suggestion[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    api<{ items: Suggestion[] }>("/suggestions").then(
      (r) => live && (setItems(r.items), setError("")),
      (err: unknown) => live && setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
    return () => {
      live = false;
    };
  }, [version, attempt]);

  async function answer(s: Suggestion, how: "accept" | "ignore") {
    setBusy(s.id);
    setNote("");
    try {
      await api(`/suggestions/${s.id}/${how}`, { method: "POST" });
      setItems((list) => (list ?? []).filter((x) => x.id !== s.id));
      setNote(how === "accept" ? f.accepted(s.target.name) : f.ignored);
      if (how === "accept") onChanged();
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
    setBusy("");
  }

  return (
    <div className={styles.found}>
      <h3 className={styles.formTitle}>
        {t.documents.foundTitle}
        {items && items.length > 0 && <span className="quiet"> ({items.length})</span>}
      </h3>
      <div role="status" aria-live="polite">{note && <p className="quiet" style={{ margin: 0 }}>{note}</p>}</div>
      {error && (
        <div className={styles.row}>
          <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>
          <button type="button" className="btn btn-outline" onClick={() => { setError(""); setAttempt((n) => n + 1); }}>
            {t.found.retry}
          </button>
        </div>
      )}
      {items === null ? null : items.length === 0 ? (
        <p className="quiet" style={{ margin: 0 }}>{f.none}</p>
      ) : (
        <>
          <p className="quiet" style={{ margin: 0 }}>{f.lead}</p>
          <ul className={`${styles.suggestions} appear-list`}>
            {items.map((s) => {
              const field = t.assets.fields[s.field] ?? s.field;
              const kindWord = t.assets.kindOne[s.target.kind] ?? s.target.kind;
              const what = `${kindWord.charAt(0).toUpperCase()}${kindWord.slice(1)} ${s.target.name}`;
              return (
                <li key={s.id} className={styles.suggestion} aria-label={`${what}: ${field}`}>
                  <p style={{ margin: 0 }}>
                    <strong>{what}</strong>
                    {s.target.new && <span className={styles.badge}>{f.new}</span>}
                    {": "}
                    {field} <strong>{shown(s.value)}</strong>
                    {!s.target.new && <span className="quiet"> {f.now(shown(s.before))}</span>}
                  </p>
                  <p className="quiet" style={{ margin: 0, fontSize: 14 }}>
                    {f.from(s.document.name, s.to_page && s.to_page !== s.page ? t.reading.pages(s.page, s.to_page) : t.reading.page(s.page))}
                    {" "}“{s.quote}”
                  </p>
                  {s.document.only_start_checked && <p className="quiet" style={{ margin: 0, fontSize: 13 }}>{f.onlyStart}</p>}
                  <div className={styles.row}>
                    <button type="button" className="btn" disabled={busy !== ""} onClick={() => void answer(s, "accept")}
                      aria-label={`${f.accept}: ${what}, ${field}`}>
                      {f.accept}
                    </button>
                    <button type="button" className="btn btn-outline" disabled={busy !== ""} onClick={() => void answer(s, "ignore")}
                      aria-label={`${f.ignore}: ${what}, ${field}`}>
                      {f.ignore}
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
