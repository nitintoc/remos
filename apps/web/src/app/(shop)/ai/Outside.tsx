"use client";

// Outside AI providers (M2 step 8, decisions 0001 and 0018). The owner sees what each use of AI
// would send before adding one. The key is typed once, checked with the test question and kept
// on the server; the page never receives it back.
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

type Provider = { name: string; title: string; model: string | null; added: boolean; default: boolean };
type Use = { purpose: string; title: string; what: string; outside: "sent" | "stays_here" | "never" };
type Providers = { items: Provider[]; uses: Use[]; keep_files_inside: boolean };

export function OutsideProviders({ owner, onChanged }: { owner: boolean; onChanged: () => void }) {
  const t = messages().outside;
  const [data, setData] = useState<Providers | null>(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState<string | null>(null);
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");

  const load = useCallback(() => {
    api<Providers>("/ai/providers").then(
      (d) => { setData(d); setError(""); },
      (err: unknown) => setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
  }, []);
  useEffect(load, [load]);

  async function act(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    setNote("");
    setProblem("");
    try {
      await work();
      setNote(done);
      load();
      onChanged();
      return true;
    } catch (err) {
      setProblem(errorText(err instanceof ApiError ? err.code : "unknown"));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function add(p: Provider) {
    const ok = await act(() => api("/ai/providers", { method: "POST", body: { provider: p.name, key: key.trim() } }), t.added(p.title));
    setKey(""); // never kept in the page, whatever the outcome
    if (ok) setAdding(null);
  }

  if (error) return <LoadError message={error} onRetry={load} />;
  if (!data) return <Loading />;
  const usingOutside = data.items.some((p) => p.default);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <p className="quiet" style={{ margin: 0 }}>{t.lead}</p>

      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 12 }}>
        {data.items.map((p) => (
          <li key={p.name} className="panel" aria-label={p.title} style={{ display: "flex", flexDirection: "column", gap: 8, padding: 14 }}>
            <p style={{ margin: 0 }}>
              <strong>{p.title}</strong>{" "}
              <span className="quiet">{p.default ? t.isDefault : p.added ? t.isAdded : t.notAdded}</span>
            </p>
            {p.model && <p className="quiet" style={{ margin: 0 }}>{t.model(p.model)}</p>}
            {owner && !p.added && adding !== p.name && (
              <div><button type="button" className="btn btn-outline" disabled={busy} onClick={() => { setAdding(p.name); setNote(""); setProblem(""); }}>{t.add}</button></div>
            )}
            {owner && adding === p.name && (
              <form onSubmit={(e) => { e.preventDefault(); void add(p); }} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <p style={{ margin: 0 }}>{t.keyHelp(p.title)}</p>
                <div className="field">
                  <label htmlFor={`key-${p.name}`}>{t.keyLabel}</label>
                  <input id={`key-${p.name}`} className="input" type="password" autoComplete="off" spellCheck={false}
                    value={key} onChange={(e) => setKey(e.target.value)} />
                </div>
                <p className="quiet" style={{ margin: 0 }}>{t.keyNote}</p>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button type="submit" className="btn" disabled={busy || key.trim().length < 20}>{busy ? t.checking : t.checkAndAdd}</button>
                  <button type="button" className="btn btn-outline" disabled={busy} onClick={() => { setAdding(null); setKey(""); }}>{t.cancel}</button>
                </div>
              </form>
            )}
            {owner && p.added && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {!p.default && (
                  <button type="button" className="btn btn-outline" disabled={busy}
                    onClick={() => void act(() => api("/ai/default", { method: "PUT", body: { provider: p.name } }), t.nowDefault(p.title))}>
                    {t.useForAll}
                  </button>
                )}
                <button type="button" className="btn btn-outline" disabled={busy}
                  onClick={() => void act(() => api(`/ai/providers/${p.name}`, { method: "DELETE" }), t.removed(p.title))}>
                  {t.remove}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>

      {owner && usingOutside && (
        <div>
          <button type="button" className="btn btn-outline" disabled={busy}
            onClick={() => void act(() => api("/ai/default", { method: "PUT", body: { provider: "local" } }), t.backToLocal)}>
            {t.useLocal}
          </button>
        </div>
      )}
      {!owner && <p className="quiet" style={{ margin: 0 }}>{t.ownerOnly}</p>}
      <p role="status" className="quiet" style={{ margin: 0, minHeight: "1.5em" }}>{note}</p>
      {problem && <p role="alert" className="error" style={{ margin: 0 }}>{problem}</p>}

      <h3 style={{ margin: 0, fontSize: 18 }}>{t.usesTitle}</h3>
      <div style={{ overflowX: "auto" }}>
        <table style={{ borderCollapse: "collapse", width: "100%" }}>
          <thead>
            <tr>
              <th scope="col" style={{ textAlign: "left", padding: "6px 8px" }}>{t.useCol}</th>
              <th scope="col" style={{ textAlign: "left", padding: "6px 8px" }}>{t.whatCol}</th>
              <th scope="col" style={{ textAlign: "left", padding: "6px 8px" }}>{t.outsideCol}</th>
            </tr>
          </thead>
          <tbody>
            {data.uses.map((u) => (
              <tr key={u.purpose}>
                <th scope="row" style={{ textAlign: "left", fontWeight: 400, padding: "6px 8px" }}>{u.title}</th>
                <td style={{ padding: "6px 8px" }} className="quiet">{u.what}</td>
                <td style={{ padding: "6px 8px" }}>{t.outside[u.outside]}</td>
              </tr>
            ))}
            <tr>
              <th scope="row" style={{ textAlign: "left", fontWeight: 400, padding: "6px 8px" }}>{t.wagesRow}</th>
              <td style={{ padding: "6px 8px" }} className="quiet">{t.wagesWhat}</td>
              <td style={{ padding: "6px 8px" }}>{t.outside.never}</td>
            </tr>
          </tbody>
        </table>
      </div>
      {data.keep_files_inside && <p className="quiet" style={{ margin: 0 }}>{t.documentsHere}</p>}
    </div>
  );
}
