"use client";

// "Start with a request" (SPEC 6.1 trigger "request"; 6.5 test runs). The run id is made here, once
// per form, so a second click starts nothing new (SPEC 6.3). The request text is the customer's:
// data, never instructions (rule 10). The STEP file is uploaded first and passed by id only.
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ApiError, api, uploadFile, type Asset } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

export function StartRun({ name, lineageId, mode, versionId, onCancel }: {
  name: string;
  lineageId: string;
  mode: "live" | "test";
  versionId?: string;
  onCancel: () => void;
}) {
  const t = messages().runs;
  const router = useRouter();
  const runId = useRef(crypto.randomUUID());
  const [text, setText] = useState("");
  const [sender, setSender] = useState("");
  const [subject, setSubject] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [due, setDue] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [bad, setBad] = useState<Record<string, string>>({});
  const id = `start-${lineageId}`;

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem("");
    setBad({});
    try {
      let cad: string | null = null;
      if (file) cad = (await uploadFile<Asset>(file)).file_id;
      await api<{ id: string }>(`/workflows/${lineageId}/runs`, {
        method: "POST",
        body: {
          run_id: runId.current,
          mode,
          version_id: mode === "test" ? versionId : undefined,
          request: { text, sender: sender.trim() || null, subject, cad_file: cad },
          // The end of the chosen day in this person's own time zone.
          due_at: due ? new Date(`${due}T23:59:00`).toISOString() : undefined,
        },
      });
      router.push(`/runs/${runId.current}`);
    } catch (err) {
      setBusy(false);
      const fields = err instanceof ApiError ? err.fields : [];
      const mine: Record<string, string> = {};
      for (const f of fields) {
        const key = f.field.split(".").pop() ?? "";
        if (key === "sender") mine.sender = t.question.fields.invalid_email!;
        else if (key === "text" || key === "subject") mine[key] = errorText(f.code);
      }
      setBad(mine);
      if (!Object.keys(mine).length) setProblem(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
  }

  return (
    <form onSubmit={(e) => void start(e)} className="panel" aria-labelledby={`${id}-title`}
      style={{ padding: 20, display: "flex", flexDirection: "column", gap: 14 }}>
      <h2 id={`${id}-title`} style={{ fontSize: 20, margin: 0 }}>{mode === "test" ? t.testTitle(name) : t.startTitle(name)}</h2>
      {mode === "test" && <p className="quiet" style={{ margin: 0 }}>{t.testNote}</p>}
      <div className="field">
        <label htmlFor={`${id}-text`}>{t.text}</label>
        <textarea id={`${id}-text`} className="input" rows={6} maxLength={20000} value={text}
          aria-describedby={`${id}-text-hint`} onChange={(e) => setText(e.target.value)} aria-invalid={!!bad.text || undefined} />
        <span id={`${id}-text-hint`} className="quiet">{t.textHint}</span>
        {bad.text && <span className="error">{bad.text}</span>}
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 16 }}>
        <div className="field" style={{ flex: "1 1 240px" }}>
          <label htmlFor={`${id}-sender`}>{t.sender}</label>
          <input id={`${id}-sender`} className="input" type="email" autoComplete="off" value={sender}
            onChange={(e) => setSender(e.target.value)} aria-invalid={!!bad.sender || undefined} />
          {bad.sender && <span className="error">{bad.sender}</span>}
        </div>
        <div className="field" style={{ flex: "1 1 240px" }}>
          <label htmlFor={`${id}-subject`}>{t.subject}</label>
          <input id={`${id}-subject`} className="input" maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} />
        </div>
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 16 }}>
        <div className="field" style={{ flex: "1 1 240px" }}>
          <label htmlFor={`${id}-file`}>{t.cadFile}</label>
          <input id={`${id}-file`} type="file" accept=".step,.stp" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
        {mode === "live" && (
          <div className="field" style={{ flex: "0 1 220px" }}>
            <label htmlFor={`${id}-due`}>{t.dueDate}</label>
            <input id={`${id}-due`} className="input" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
          </div>
        )}
      </div>
      {problem && <p className="error" role="alert" style={{ margin: 0 }}>{problem}</p>}
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
        <button type="submit" className="btn btn-main" disabled={busy}>{busy ? t.starting : mode === "test" ? t.goTest : t.go}</button>
        <button type="button" className="btn btn-outline" disabled={busy} onClick={onCancel}>{t.cancel}</button>
      </div>
    </form>
  );
}
