"use client";

import { useState } from "react";
import { ApiError, api, type Asset, type Wage } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { normaliseNumber } from "./fields";
import styles from "./assets.module.css";

/**
 * Wages, for owners only (rule 9). Nothing is loaded until "Show wages" is chosen, and the
 * server logs each viewing. Wages are kept in this component only and dropped on "Hide wages".
 */
export function Wages({ people }: { people: Asset[] }) {
  const t = messages();
  const [wages, setWages] = useState<Wage[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [person, setPerson] = useState("");
  const [amount, setAmount] = useState("");
  const [from, setFrom] = useState(() => new Date().toISOString().slice(0, 10));
  const [note, setNote] = useState("");

  async function load() {
    setBusy(true);
    setError("");
    try {
      setWages((await api<{ items: Wage[] }>("/wages")).items);
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
    setBusy(false);
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNote("");
    try {
      await api("/wages", {
        method: "POST",
        body: { person_lineage_id: person, amount_per_hour: normaliseNumber(amount), valid_from: from },
      });
      setAmount("");
      setNote(t.wages.added);
      await load();
    } catch (err) {
      setError(errorText(err instanceof ApiError ? (err.fields[0]?.code ?? err.code) : "unknown"));
      setBusy(false);
    }
  }

  if (!wages) {
    return (
      <div className={styles.row}>
        <button type="button" className="btn btn-outline" disabled={busy} onClick={load}>{t.wages.show}</button>
        <span className="quiet">{t.wages.logged}</span>
        {error && <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>}
      </div>
    );
  }

  const name = (id: string) => people.find((p) => p.lineage_id === id)?.name ?? "?";
  return (
    <section className={`panel appear ${styles.form}`} aria-label={t.wages.title}>
      <div className={styles.row} style={{ justifyContent: "space-between" }}>
        <h3 className={styles.formTitle}>{t.wages.title}</h3>
        <button type="button" className="btn btn-outline" onClick={() => setWages(null)}>{t.wages.hide}</button>
      </div>
      <p className="quiet" style={{ margin: 0 }}>{t.wages.logged}</p>
      {wages.length === 0 ? (
        <p style={{ margin: 0 }}>{t.wages.none}</p>
      ) : (
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead>
              <tr><th scope="col">{t.wages.person}</th><th scope="col">{t.wages.column}</th><th scope="col">{t.wages.validFrom}</th></tr>
            </thead>
            <tbody>
              {wages.map((w) => (
                <tr key={w.id}><td>{name(w.person_lineage_id)}</td><td>{w.amount_per_hour}</td><td>{w.valid_from}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {people.length > 0 && (
        <form onSubmit={add} className={styles.grid} aria-label={t.wages.add}>
          <div className="field">
            <label htmlFor="wage-person">{t.wages.person}</label>
            <select id="wage-person" className="input" value={person} required onChange={(e) => setPerson(e.target.value)}>
              <option value="" disabled>—</option>
              {people.map((p) => <option key={p.lineage_id} value={p.lineage_id}>{p.name}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="wage-amount">{t.wages.amount}</label>
            <input id="wage-amount" className="input" inputMode="decimal" autoComplete="off" value={amount} required
              onChange={(e) => setAmount(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="wage-from">{t.wages.validFrom}</label>
            <input id="wage-from" type="date" className="input" value={from} required onChange={(e) => setFrom(e.target.value)} />
          </div>
          <div className="field" style={{ justifyContent: "flex-end" }}>
            <button type="submit" className="btn btn-outline" disabled={busy || !person || !amount.trim()}>{t.wages.add}</button>
          </div>
        </form>
      )}
      <div role="status" aria-live="polite">
        {note && <p className="quiet" style={{ margin: 0 }}>{note}</p>}
        {error && <p className="error" style={{ margin: 0 }}>{error}</p>}
      </div>
    </section>
  );
}
