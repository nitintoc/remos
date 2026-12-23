"use client";

import { useRef, useState } from "react";
import { ApiError, uploadFile, type Asset } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import styles from "./assets.module.css";

type Note = { key: number; text: string; bad: boolean };

const MAX_FILE_BYTES = 100 * 1024 * 1024; // same as the API (REM_FILE_MAX_BYTES) and next.config.ts

/** Drop area for files. Reading them (Docling) arrives in M2; until then they are stored only. */
export function DocumentDrop({ onUploaded }: { onUploaded: (doc: Asset) => void }) {
  const t = messages();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [notes, setNotes] = useState<Note[]>([]);
  const [busy, setBusy] = useState("");

  async function send(files: FileList | File[]) {
    const list = Array.from(files);
    for (const [i, file] of list.entries()) {
      if (file.size > MAX_FILE_BYTES) {
        setNotes((n) => [{ key: Date.now() + i, text: t.documents.failed(file.name, errorText("file_too_large")), bad: true }, ...n].slice(0, 6));
        continue;
      }
      setBusy(t.documents.uploading(file.name));
      try {
        const doc = await uploadFile<Asset>(file);
        onUploaded(doc);
        setNotes((n) => [{ key: Date.now() + i, text: t.documents.uploaded(file.name), bad: false }, ...n].slice(0, 6));
      } catch (err) {
        const why = errorText(err instanceof ApiError ? err.code : "unknown");
        setNotes((n) => [{ key: Date.now() + i, text: t.documents.failed(file.name, why), bad: true }, ...n].slice(0, 6));
      }
    }
    setBusy("");
    if (input.current) input.current.value = "";
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <div className={`${styles.drop} ${over ? styles.dropOver : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) void send(e.dataTransfer.files); }}>
        <p style={{ margin: 0, fontSize: 18 }}>{t.documents.drop}</p>
        <p className="quiet" style={{ margin: 0 }}>{t.documents.types}</p>
        <input ref={input} id="document-files" type="file" multiple className="sr-only"
          onChange={(e) => { if (e.target.files?.length) void send(e.target.files); }} />
        <label htmlFor="document-files" className="btn btn-outline" style={{ alignSelf: "center" }}>{t.documents.choose}</label>
      </div>
      <div role="status" aria-live="polite">
        {busy && <p className="quiet" style={{ margin: 0 }}>{busy}</p>}
        {notes.map((n) => (
          <p key={n.key} className={n.bad ? "error" : "quiet"} style={{ margin: 0 }}>{n.text}</p>
        ))}
      </div>
    </div>
  );
}
