"use client";

import { useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type OutOfDate, type RecordEntry, type RecordRef } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import styles from "./record.module.css";

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function label(r: RecordRef): string {
  const t = messages();
  const type = t.record.types[r.type] ?? r.type;
  return r.revision ? `${r.title} · ${t.record.version(r.revision)}` : `${type}: ${r.title}`;
}

export default function RecordPage() {
  const t = messages();
  const [stale, setStale] = useState<OutOfDate[] | null>(null);
  const [entries, setEntries] = useState<RecordRef[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<{ where: "stale" | "entries"; type: string; id: string } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    const q = query.trim();
    const timer = setTimeout(() => {
      Promise.all([
        api<{ items: OutOfDate[] }>("/record/out-of-date"),
        api<{ items: RecordRef[] }>(`/record/entries${q ? `?q=${encodeURIComponent(q)}` : ""}`),
      ]).then(
        ([s, e]) => {
          if (!live) return;
          setError("");
          setStale(s.items);
          setEntries(e.items);
        },
        (err: unknown) => live && setError(errorText(err instanceof ApiError ? err.code : "unknown")),
      );
    }, q ? 250 : 0);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query, attempt]);

  if (error && !entries) return <LoadError message={error} onRetry={() => { setError(""); setAttempt((n) => n + 1); }} />;
  if (!stale || !entries) return <Loading />;

  const staleIds = new Set(stale.map((s) => s.id));

  return (
    <div className={`${styles.page} appear`}>
      <h1>{t.record.title}</h1>

      <section className={styles.section} aria-labelledby="h-stale">
        <h2 id="h-stale">{t.record.outOfDate}</h2>
        {stale.length === 0 ? (
          <p className="quiet" style={{ margin: 0 }}>{t.record.outOfDateNone}</p>
        ) : (
          <>
            <p className="quiet" style={{ margin: 0 }}>{t.record.outOfDateLead}</p>
            <ul className={`${styles.list} appear-list`}>
              {stale.map((s) => (
                <li key={`${s.type}-${s.id}`} className={styles.item}>
                  <button type="button" className={styles.entry}
                    onClick={() => setOpen(open?.where === "stale" && open.id === s.id ? null : { where: "stale", type: s.type, id: s.id })}
                    aria-expanded={open?.where === "stale" && open.id === s.id}>
                    <span className={styles.stale}>{t.record.outOfDate}</span>
                    <span>{label(s)}</span>
                  </button>
                  {open?.where === "stale" && open.id === s.id && <EntryDetail type={s.type} id={s.id} onOpen={(o) => setOpen({ ...o, where: "stale" })} />}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <section className={styles.section} aria-labelledby="h-entries">
        <h2 id="h-entries">{t.record.entries}</h2>
        <div className="field">
          <label htmlFor="record-search">{t.record.search}</label>
          <input id="record-search" type="search" className="input" value={query} placeholder={t.record.searchHint}
            autoComplete="off" onChange={(e) => setQuery(e.target.value)} />
        </div>
        <p className="quiet" style={{ margin: 0 }}>{t.record.later}</p>
        {entries.length === 0 ? (
          <p style={{ margin: 0 }}>{query.trim() ? t.assets.noMatch : t.record.empty}</p>
        ) : (
          <ol className={`${styles.list} appear-list`}>
            {entries.map((e) => (
              <li key={`${e.type}-${e.id}`} className={styles.item}>
                <button type="button" className={styles.entry} onClick={() => setOpen(open?.where === "entries" && open.id === e.id ? null : { where: "entries", type: e.type, id: e.id })}
                  aria-expanded={open?.where === "entries" && open.id === e.id}>
                  <span className="quiet">{when(e.created_at)}</span>
                  <span>{label(e)}</span>
                  {staleIds.has(e.id) && <span className={styles.stale}>{t.record.outOfDate}</span>}
                </button>
                {open?.where === "entries" && open.id === e.id && <EntryDetail type={e.type} id={e.id} onOpen={(o) => setOpen({ ...o, where: "entries" })} />}
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}

function EntryDetail({ type, id, onOpen }: { type: string; id: string; onOpen: (o: { type: string; id: string }) => void }) {
  const t = messages();
  const [entry, setEntry] = useState<RecordEntry | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api<RecordEntry>(`/record/entries/${type}/${id}`).then(
      (e) => live && setEntry(e),
      (err: unknown) => live && setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
    return () => {
      live = false;
    };
  }, [type, id]);

  if (error) return <p role="alert" className="error">{error}</p>;
  if (!entry) return <Loading />;

  const links = (title: string, refs: RecordRef[]) => (
    <div>
      <h3 className={styles.small}>{title}</h3>
      {refs.length === 0 ? (
        <p className="quiet" style={{ margin: 0 }}>{t.record.nothing}</p>
      ) : (
        <ul className={styles.links}>
          {refs.map((r) => (
            <li key={`${r.type}-${r.id}`}>
              <button type="button" className="btn-link" onClick={() => onOpen({ type: r.type, id: r.id })}>{label(r)}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );

  return (
    <div className={`panel appear ${styles.detail}`}>
      {entry.out_of_date && (
        <p className="error" style={{ margin: 0 }}>
          {t.record.because(entry.because_entries.map((b) => label(b)).join(", "))}
        </p>
      )}
      {links(t.record.basedOn, entry.based_on)}
      {links(t.record.usedBy, entry.used_by)}
    </div>
  );
}
