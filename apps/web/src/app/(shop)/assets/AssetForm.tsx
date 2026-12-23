"use client";

import { useState } from "react";
import { ApiError, api, type Asset } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { FIELDS, normaliseNumber, type Kind } from "./fields";
import styles from "./assets.module.css";

type Props = {
  kind: Kind;
  asset: Asset | null; // null: a new entry
  machines: Asset[];
  onSaved: (saved: Asset) => void;
  onCancel: () => void;
};

function initial(asset: Asset | null, kind: Kind): Record<string, string | string[]> {
  const values: Record<string, string | string[]> = { name: asset?.name ?? "" };
  for (const f of FIELDS[kind]) {
    const v = asset?.data[f.key];
    values[f.key] = f.type === "machines" ? ((v as string[] | undefined) ?? []) : v == null ? "" : String(v);
  }
  return values;
}

export function AssetForm({ kind, asset, machines, onSaved, onCancel }: Props) {
  const t = messages();
  const [values, setValues] = useState(() => initial(asset, kind));
  const [archived, setArchived] = useState(asset?.archived ?? false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const nameLabel = kind === "labour_rate" ? t.assets.labourRoleName : t.assets.fields.name!;
  const formId = `asset-form-${asset?.lineage_id ?? "new"}`;

  function set(key: string, value: string | string[]) {
    setValues((v) => ({ ...v, [key]: value }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setFieldErrors({});
    const data: Record<string, unknown> = {};
    for (const f of FIELDS[kind]) {
      const v = values[f.key];
      if (f.type === "machines") data[f.key] = v;
      else if (typeof v === "string" && v.trim()) data[f.key] = f.type === "text" ? v.trim() : normaliseNumber(v);
    }
    const name = String(values.name ?? "");
    try {
      const saved = asset
        ? await api<Asset>(`/assets/${asset.lineage_id}/revisions`, {
            method: "POST",
            body: { base_revision: asset.revision, name, data, archived },
          })
        : await api<Asset>("/assets", { method: "POST", body: { kind, name, data } });
      onSaved(saved);
    } catch (err) {
      const code = err instanceof ApiError ? err.code : "unknown";
      if (err instanceof ApiError && err.fields.length) {
        const byField: Record<string, string> = {};
        for (const f of err.fields) byField[f.field.replace(/^data\./, "")] = errorText(f.code);
        setFieldErrors(byField);
      }
      setError(errorText(code));
      setBusy(false);
    }
  }

  return (
    <form id={formId} className={`panel appear ${styles.form}`} onSubmit={submit} noValidate
      aria-label={asset ? t.assets.editing(asset.name) : t.assets.adding(t.assets.kindOne[kind]!)}>
      <h3 className={styles.formTitle}>{asset ? t.assets.editing(asset.name) : t.assets.adding(t.assets.kindOne[kind]!)}</h3>
      <div className={styles.grid}>
        <Field id={`${formId}-name`} label={nameLabel} error={fieldErrors.name}>
          <input id={`${formId}-name`} className="input" value={String(values.name)} required autoFocus
            aria-invalid={fieldErrors.name ? true : undefined} aria-describedby={fieldErrors.name ? `${formId}-name-err` : undefined}
            onChange={(e) => set("name", e.target.value)} />
        </Field>
        {FIELDS[kind].map((f) => {
          const id = `${formId}-${f.key}`;
          const err = fieldErrors[f.key];
          if (f.type === "machines") {
            const chosen = values[f.key] as string[];
            return (
              <fieldset key={f.key} className={styles.fieldset}>
                <legend>{t.assets.fields[f.key]}</legend>
                {machines.length === 0 && <p className="quiet" style={{ margin: 0 }}>{t.assets.noMachines}</p>}
                <div className={styles.checks}>
                  {machines.map((m) => (
                    <label key={m.lineage_id} className={styles.check}>
                      <input type="checkbox" checked={chosen.includes(m.lineage_id)}
                        onChange={(e) => set(f.key, e.target.checked ? [...chosen, m.lineage_id] : chosen.filter((x) => x !== m.lineage_id))} />
                      {m.name}
                    </label>
                  ))}
                </div>
                {err && <p className="error" style={{ margin: 0 }}>{err}</p>}
              </fieldset>
            );
          }
          return (
            <Field key={f.key} id={id} label={t.assets.fields[f.key]!} error={err}>
              <input id={id} className="input" value={String(values[f.key])} autoComplete="off"
                inputMode={f.type === "text" ? undefined : f.type === "whole" ? "numeric" : "decimal"}
                aria-invalid={err ? true : undefined} aria-describedby={err ? `${id}-err` : undefined}
                onChange={(e) => set(f.key, e.target.value)} />
            </Field>
          );
        })}
      </div>
      {asset && (
        <label className={styles.check}>
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
          <span>
            {t.assets.archive}
            <span className="quiet" style={{ display: "block" }}>{t.assets.archiveNote}</span>
          </span>
        </label>
      )}
      {error && <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>}
      <div className={styles.row}>
        <button type="submit" className="btn btn-main" disabled={busy}>{busy ? t.assets.saving : t.assets.save}</button>
        <button type="button" className="btn btn-outline" onClick={onCancel}>{t.assets.cancel}</button>
      </div>
    </form>
  );
}

function Field({ id, label, error, children }: { id: string; label: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {error && <span id={`${id}-err`} className="error">{error}</span>}
    </div>
  );
}
