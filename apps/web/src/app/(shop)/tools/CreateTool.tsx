"use client";

// "Create tool" (section 9.4, 11.4): two ways, Use AI or a Python script, ending on the same
// editor. While AI drafts, the blob works and Cancel aborts the request (the server stops AI).
// A workflow draft opens it with the description of the tool it needs already filled in.
import { useEffect, useRef, useState } from "react";
import { Blob } from "@/components/Blob";
import { ApiError, api, type ScriptRead, type ToolDraft } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { PYTHON_START, rowFrom, type EditorStart } from "./ToolEditor";

export function CreateTool({ onStart, onBack, initialDescription = "" }: {
  onStart: (start: EditorStart) => void; onBack: () => void; initialDescription?: string;
}) {
  const t = messages().tools;
  const [describe, setDescribe] = useState(initialDescription);
  const [error, setError] = useState("");
  const [pyError, setPyError] = useState("");
  const [working, setWorking] = useState(false);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  async function askAi(ev: React.FormEvent) {
    ev.preventDefault();
    const text = describe.trim();
    if (!text) { setError(t.pick.describeFirst); return; }
    setError("");
    setWorking(true);
    const controller = new AbortController();
    abort.current = controller;
    try {
      const draft = await api<ToolDraft>("/tools/draft/ai", { method: "POST", body: { description: text }, signal: controller.signal });
      onStart({
        mode: "ai",
        name: draft.definition.name,
        description: draft.definition.description,
        inputs: draft.definition.inputs.map(rowFrom),
        outputs: draft.definition.outputs.map(rowFrom),
        code: draft.code,
      });
    } catch (err) {
      const code = err instanceof ApiError ? err.code : "unknown";
      if (abort.current === controller) setError(code === "cancelled" ? t.cancelled : errorText(code));
      setWorking(false);
    }
  }

  async function startPython(code: string) {
    setPyError("");
    try {
      const read = await api<ScriptRead>("/tools/script/read", { method: "POST", body: { code } });
      const base = code.trim() ? read : { inputs: [], outputs: [], problems: [] };
      onStart({
        mode: "python",
        name: "",
        description: "",
        inputs: base.inputs.map(rowFrom),
        outputs: base.outputs.map(rowFrom),
        code,
      });
    } catch (err) {
      setPyError(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
  }

  async function chooseFile(file: File) {
    if (file.size > 20_000) { setPyError(errorText("script_too_long")); return; }
    await startPython(await file.text());
  }

  if (working) {
    return (
      <div role="status" className="appear" style={{ maxWidth: 760, paddingTop: 60, display: "flex", flexDirection: "column", gap: 26 }}>
        <p style={{ margin: 0, fontSize: 32, lineHeight: 1.2, overflowWrap: "anywhere" }}>“{describe.trim()}”</p>
        <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
          <Blob size={96} cells={17} energy={1} />
          <span className="quiet" style={{ fontSize: 18, flex: "1 1 240px" }}>{t.thinking}</span>
        </div>
        <div><button type="button" className="btn btn-outline" onClick={() => { abort.current?.abort(); }}>{t.cancel}</button></div>
      </div>
    );
  }

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 32 }}>
      <header>
        <h1>{t.pick.title}</h1>
        <p className="quiet" style={{ margin: "8px 0 0", maxWidth: 600 }}>{t.pick.lead}</p>
      </header>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "stretch", gap: 16 }}>
        <form onSubmit={(ev) => void askAi(ev)} className="panel" style={{ flex: "3 1 420px", minWidth: 0, padding: 28, display: "flex", flexDirection: "column", gap: 18 }}>
          <label htmlFor="tool-describe" style={{ fontSize: 24 }}>{t.pick.aiTitle}</label>
          <textarea id="tool-describe" className="input" rows={4} value={describe} maxLength={2000}
            placeholder={t.pick.aiPlaceholder} onChange={(ev) => setDescribe(ev.target.value)}
            style={{ fontSize: 18, resize: "vertical", paddingTop: 12 }} />
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {t.pick.ideas.map((idea) => (
              <button key={idea} type="button" className="chip" onClick={() => setDescribe(idea)}>{idea}</button>
            ))}
          </div>
          <div style={{ marginTop: "auto", display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-main">{t.pick.write}</button>
            {error && <span role="alert" className="error">{error}</span>}
          </div>
        </form>
        <section aria-labelledby="tool-python" className="panel" style={{ flex: "2 1 320px", minWidth: 0, padding: 28, display: "flex", flexDirection: "column", gap: 18 }}>
          <h2 id="tool-python" style={{ margin: 0, fontSize: 24 }}>{t.pick.pyTitle}</h2>
          <p className="quiet" style={{ margin: 0 }}>{t.pick.pyLead}</p>
          <pre style={{ margin: 0, padding: 16, borderRadius: 10, background: "#000", fontFamily: "ui-monospace, Menlo, Consolas, monospace", fontSize: 15, lineHeight: 1.6, overflowX: "auto" }}>{t.pick.pyExample}</pre>
          <div style={{ marginTop: "auto", display: "flex", flexWrap: "wrap", gap: 10 }}>
            <input id="tool-file" type="file" accept=".py,text/x-python" className="sr-only"
              onChange={(ev) => { const f = ev.target.files?.[0]; if (f) void chooseFile(f); ev.target.value = ""; }} />
            <label htmlFor="tool-file" className="btn btn-main">{t.pick.choose}</label>
            <button type="button" className="btn btn-outline" onClick={() => void startPython(PYTHON_START)}>{t.pick.blank}</button>
          </div>
          {pyError && <p role="alert" className="error" style={{ margin: 0 }}>{pyError}</p>}
        </section>
      </div>
      <div><button type="button" className="btn btn-link" onClick={onBack}>{t.pick.back}</button></div>
    </div>
  );
}
