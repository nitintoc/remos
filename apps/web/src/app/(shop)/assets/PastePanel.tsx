"use client";

import { useState } from "react";
import { ApiError, api, type PastePreview } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import type { Kind } from "./fields";
import styles from "./assets.module.css";

export function PastePanel({ kind, onSaved, onCancel }: { kind: Kind; onSaved: (n: number) => void; onCancel: () => void }) {
  const t = messages();
  const kindName = t.assets.kinds[kind]!.toLowerCase();
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<PastePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const id = `paste-${kind}`;

  async function check() {
    setBusy(true);
    setError("");
    try {
      setPreview(await api<PastePreview>("/assets/paste/preview", { method: "POST", body: { kind, text } }));
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
    setBusy(false);
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      const r = await api<{ created: number }>("/assets/paste", { method: "POST", body: { kind, text } });
      onSaved(r.created);
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
      setBusy(false);
    }
  }

  const bad = preview?.rows.filter((r) => r.errors.length) ?? [];
  const fields = preview?.columns.filter((c) => c.field) ?? [];
  const canSave = !!preview?.ok && !busy;

  return (
    <section className={`panel appear ${styles.form}`} aria-label={t.paste.title(kindName)}>
      <h3 className={styles.formTitle}>{t.paste.title(kindName)}</h3>
      <p className="quiet" style={{ margin: 0 }}>{t.paste.lead}</p>
      <div className="field">
        <label htmlFor={id}>{t.paste.label}</label>
        <textarea id={id} className={`input ${styles.textarea}`} value={text} spellCheck={false}
          onChange={(e) => { setText(e.target.value); setPreview(null); }} />
      </div>
      <div className={styles.row}>
        {!preview?.ok && (
          <button type="button" className="btn btn-main" disabled={busy || !text.trim()} onClick={check}>
            {busy ? t.paste.checking : t.paste.preview}
          </button>
        )}
        {preview?.ok && (
          <button type="button" className="btn btn-main" disabled={!canSave} onClick={save}>
            {busy ? t.assets.saving : t.paste.save(preview.rows.length)}
          </button>
        )}
        <button type="button" className="btn btn-outline" onClick={onCancel}>{t.assets.cancel}</button>
      </div>
      {error && <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>}

      {preview && (
        <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {preview.problems.map((p) => (
            <p key={p.code} role="alert" className="error" style={{ margin: 0 }}>{t.paste.problems[p.code] ?? errorText(p.code)}</p>
          ))}
          {preview.rows.length > 0 && (
            <p role="status" style={{ margin: 0 }} className={bad.length ? "error" : undefined}>
              {bad.length ? t.paste.rowsBad(bad.length) : t.paste.rowsOk(preview.rows.length)}
            </p>
          )}
          {bad.length > 0 && (
            <ul className={styles.problems} aria-label={t.paste.problem}>
              {bad.flatMap((r) => r.errors.map((e) => (
                <li key={`${r.row}-${e.column}-${e.code}`}>{t.paste.cell(r.row, e.column, errorText(e.code))}</li>
              )))}
            </ul>
          )}
          {preview.ignored_columns.length > 0 && (
            <p className="quiet" style={{ margin: 0 }}>{t.paste.ignored(preview.ignored_columns.join(", "))}</p>
          )}
          {preview.rows.length > 0 && (
            <div className={styles.scroll}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th scope="col">{t.paste.row}</th>
                    {fields.map((c) => <th key={c.header} scope="col">{c.header}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((r) => (
                    <tr key={r.row} className={r.errors.length ? styles.badRow : undefined}>
                      <td>{r.row}</td>
                      {fields.map((c) => {
                        const err = r.errors.find((e) => e.column === c.header);
                        const v = r.values[c.field!];
                        return (
                          <td key={c.header} className={err ? styles.badCell : undefined}>
                            {err ? errorText(err.code) : Array.isArray(v) ? `${v.length}` : v == null || v === "" ? t.common.missing : String(v)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
