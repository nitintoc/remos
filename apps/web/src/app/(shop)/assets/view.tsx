"use client";

import { useCallback, useEffect, useState } from "react";
import { useSession } from "@/components/session";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type Asset } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { AssetForm } from "./AssetForm";
import { DocumentDrop } from "./Documents";
import { COLUMNS, EDITABLE, FIELDS, KINDS, type Kind } from "./fields";
import { formatValue, isMissing } from "./format";
import { HistoryPanel } from "./HistoryPanel";
import { PastePanel } from "./PastePanel";
import { FoundInDocuments } from "./Suggestions";
import { ReadTextPanel, canShowText, readWords, useReads, type DocumentRead } from "./Reading";
import { Wages } from "./Wages";
import styles from "./assets.module.css";

type Panel = { kind: Kind; mode: "add" | "paste" } | { kind: Kind; mode: "edit" | "history" | "text"; asset: Asset };

export default function AssetsPage() {
  const t = messages();
  const me = useSession();
  const [all, setAll] = useState<Asset[] | null>(null); // every current asset: names for "can run"
  const [shown, setShown] = useState<Asset[] | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<Kind | "all">("all");
  const [query, setQuery] = useState("");
  const [archived, setArchived] = useState(false);
  const [panel, setPanel] = useState<Panel | null>(null);
  const [note, setNote] = useState("");
  const [version, setVersion] = useState(0);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const reads = useReads(version);

  useEffect(() => {
    let live = true;
    const q = query.trim();
    const params = new URLSearchParams();
    if (archived) params.set("include_archived", "true");
    const base = `/assets?${params.toString()}`;
    if (q) params.set("q", q);
    const timer = setTimeout(() => {
      Promise.all([api<{ items: Asset[] }>(base), q ? api<{ items: Asset[] }>(`/assets?${params.toString()}`) : null]).then(
        ([everything, found]) => {
          if (!live) return;
          setError("");
          setAll(everything.items);
          setShown((found ?? everything).items);
        },
        (err: unknown) => live && setError(errorText(err instanceof ApiError ? err.code : "unknown")),
      );
    }, q ? 250 : 0);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query, archived, version]);

  if (error && !all) return <LoadError message={error} onRetry={() => { setError(""); reload(); }} />;
  if (!all || !shown) return <Loading />;

  const machines = all.filter((a) => a.kind === "machine" && !a.archived);
  const people = all.filter((a) => a.kind === "person" && !a.archived);
  const kinds = filter === "all" ? KINDS : [filter];
  const searching = query.trim() !== "";

  function done(text: string) {
    setPanel(null);
    setNote(text);
    reload();
  }

  return (
    <div className={`${styles.page} appear`}>
      <h1>{t.assets.title}</h1>

      <div className={styles.tools}>
        <div className="field" style={{ flex: "1 1 280px" }}>
          <label htmlFor="asset-search">{t.assets.search}</label>
          <input id="asset-search" type="search" className="input" value={query} placeholder={t.assets.searchHint}
            autoComplete="off" onChange={(e) => setQuery(e.target.value)} />
        </div>
        <label className={styles.check}>
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
          {t.assets.showArchived}
        </label>
      </div>
      <div role="group" aria-label={t.assets.filter} className={styles.chips}>
        {(["all", ...KINDS] as const).map((k) => (
          <button key={k} type="button" className="chip" aria-pressed={filter === k} onClick={() => setFilter(k)}>
            {k === "all" ? t.assets.all : t.assets.kinds[k]}
          </button>
        ))}
      </div>
      <div role="status" aria-live="polite">{note && <p className="quiet" style={{ margin: 0 }}>{note}</p>}</div>
      {error && <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>}
      {searching && shown.length === 0 && <p>{t.assets.noMatch}</p>}

      {kinds.map((kind) => {
        const rows = shown.filter((a) => a.kind === kind);
        if (searching && rows.length === 0) return null;
        const mine = panel?.kind === kind ? panel : null;
        const editable = EDITABLE.includes(kind);
        return (
          <section key={kind} className={styles.section} aria-labelledby={`h-${kind}`}>
            <div className={styles.row} style={{ justifyContent: "space-between" }}>
              <h2 id={`h-${kind}`}>{t.assets.kinds[kind]}</h2>
              {editable && (
                <div className={styles.row}>
                  <button type="button" className="btn btn-outline" onClick={() => { setNote(""); setPanel({ kind, mode: "add" }); }}>
                    {t.assets.add(t.assets.kindOne[kind]!)}
                  </button>
                  <button type="button" className="btn btn-outline" onClick={() => { setNote(""); setPanel({ kind, mode: "paste" }); }}>
                    {t.assets.paste}
                  </button>
                </div>
              )}
            </div>

            {kind === "document" && (
              <>
                <DocumentDrop onUploaded={() => reload()} />
                <FoundInDocuments
                  version={version * 1000 + Object.values(reads).filter((r) => r.finding_facts).length}
                  onChanged={reload} />
              </>
            )}

            {mine?.mode === "add" && (
              <AssetForm kind={kind} asset={null} machines={machines} onCancel={() => setPanel(null)} onSaved={() => done(t.assets.added)} />
            )}
            {mine?.mode === "edit" && (
              <AssetForm key={mine.asset.id} kind={kind} asset={mine.asset} machines={machines}
                onCancel={() => setPanel(null)} onSaved={() => done(t.assets.saved)} />
            )}
            {mine?.mode === "paste" && (
              <PastePanel kind={kind} onCancel={() => setPanel(null)} onSaved={(n) => done(t.paste.saved(n))} />
            )}
            {mine?.mode === "text" && (
              <ReadTextPanel key={mine.asset.id} asset={mine.asset} onClose={() => setPanel(null)} />
            )}
            {mine?.mode === "history" && (
              <HistoryPanel key={mine.asset.id} asset={mine.asset} machines={machines} onClose={() => setPanel(null)} />
            )}

            {rows.length === 0 ? (
              <p className="quiet" style={{ margin: 0 }}>{t.assets.empty(t.assets.kinds[kind]!.toLowerCase())}</p>
            ) : (
              <AssetTable kind={kind} rows={rows} machines={machines} reads={reads}
                onReadAgain={(a) => {
                  setNote("");
                  api(`/documents/${a.file_id}/read-again`, { method: "POST" }).then(
                    () => { setNote(t.reading.readingAgain(a.name)); reload(); },
                    (err: unknown) => setError(errorText(err instanceof ApiError ? err.code : "unknown")),
                  );
                }}
                onText={(a) => { setNote(""); setPanel({ kind, mode: "text", asset: a }); }}
                onEdit={(a) => { setNote(""); setPanel({ kind, mode: "edit", asset: a }); }}
                onHistory={(a) => { setNote(""); setPanel({ kind, mode: "history", asset: a }); }} />
            )}

            {kind === "person" && me.user.role === "owner" && <Wages people={people} />}
          </section>
        );
      })}
    </div>
  );
}

function AssetTable({ kind, rows, machines, reads, onReadAgain, onText, onEdit, onHistory }: {
  kind: Kind; rows: Asset[]; machines: Asset[]; reads: Record<string, DocumentRead>;
  onReadAgain: (a: Asset) => void; onText: (a: Asset) => void; onEdit: (a: Asset) => void; onHistory: (a: Asset) => void;
}) {
  const t = messages();
  const editable = EDITABLE.includes(kind);
  const types = Object.fromEntries(FIELDS[kind].map((f) => [f.key, f.type]));
  return (
    <div className={styles.scroll}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">{kind === "labour_rate" ? t.assets.labourRoleName : kind === "document" ? t.assets.fields.file_name : t.assets.fields.name}</th>
            {COLUMNS[kind].map((c) => <th key={c} scope="col">{t.assets.fields[c]}</th>)}
            <th scope="col"><span className="sr-only">{t.assets.actions}</span></th>
          </tr>
        </thead>
        <tbody className="appear-list">
          {rows.map((a) => (
            <tr key={a.lineage_id} className={a.archived ? styles.archived : undefined}>
              <th scope="row">
                {kind === "document" && a.file_id ? (
                  <a href={`/api/files/${a.file_id}`} download>{a.name}</a>
                ) : a.name}
                {a.match && (
                  <span className={styles.match}>
                    {a.match.to_page && a.match.to_page !== a.match.page
                      ? t.reading.pages(a.match.page, a.match.to_page)
                      : t.reading.page(a.match.page)}
                    : {a.match.snippet}
                  </span>
                )}
                {a.flags.includes("reorder") && <span className={styles.reorder}>{t.assets.reorder}</span>}
                {a.archived && <span className={styles.badge}>{t.assets.fields.archived}</span>}
              </th>
              {COLUMNS[kind].map((c) => (
                <Cell key={c} asset={a} column={c} type={types[c]} machines={machines} read={a.file_id ? reads[a.file_id] : undefined} />
              ))}
              <td className={styles.actions}>
                {kind === "document" && a.file_id && canShowText(reads[a.file_id]) && (
                  <button type="button" className="btn-link" onClick={() => onText(a)} aria-label={`${t.reading.show}: ${a.name}`}>
                    {t.reading.show}
                  </button>
                )}
                {kind === "document" && a.file_id && reads[a.file_id]?.can_read_again && (
                  <button type="button" className="btn-link" onClick={() => onReadAgain(a)} aria-label={`${t.reading.again}: ${a.name}`}>
                    {t.reading.again}
                  </button>
                )}
                {editable && (
                  <button type="button" className="btn-link" onClick={() => onEdit(a)} aria-label={`${t.assets.edit}: ${a.name}`}>
                    {t.assets.edit}
                  </button>
                )}
                <button type="button" className="btn-link" onClick={() => onHistory(a)} aria-label={`${t.assets.history}: ${a.name}`}>
                  {t.assets.history}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Cell({ asset, column, type, machines, read }: {
  asset: Asset; column: string; type?: string; machines: Asset[]; read?: DocumentRead;
}) {
  const t = messages();
  const d = asset.data;
  let text: string;
  let missing: boolean;
  if (asset.kind === "document" && (column === "status" || column === "recognised_type")) {
    const words = readWords(read);
    missing = column === "recognised_type" && words.typeMissing && read?.state !== "unreadable";
    text = column === "status" ? words.status : words.type;
  } else if (column === "travel") {
    const parts = [d.travel_x_mm, d.travel_y_mm, d.travel_z_mm];
    missing = parts.every(isMissing);
    text = missing ? t.common.missing : parts.map((p) => (isMissing(p) ? "?" : String(p))).join(" × ");
  } else if (column === "status") {
    missing = false;
    text = t.assets.statusNames[String(d.status)] ?? String(d.status);
  } else if (column === "recognised_type" && isMissing(d.recognised_type)) {
    missing = true;
    text = t.assets.notReadType;
  } else {
    missing = isMissing(d[column]);
    text = formatValue(d[column], type === "machines" ? "machines" : "text", machines);
  }
  return <td className={missing ? styles.missing : undefined}>{text}</td>;
}
