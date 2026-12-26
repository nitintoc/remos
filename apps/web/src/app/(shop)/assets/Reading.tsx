"use client";

import { useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type Asset } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import styles from "./assets.module.css";

/** Where reading stands for one document (GET /api/documents/reads, M2 step 7.3). */
export type DocumentRead = {
  state: "waiting" | "reading" | "read" | "unreadable";
  error: string | null;
  recognised_type: string | null;
  recognising: boolean;
  pages: number | null;
  read_pages: number | null;
  truncated: boolean;
  text_cut: boolean;
  has_text: boolean;
  finding_facts: boolean;
  can_read_again: boolean;
};

type Block = { page: number; to_page: number | null; text: string };
type ReadText = { pages: number | null; read_pages: number | null; truncated: boolean; text_cut: boolean; blocks: Block[] };

const POLL_MS = 5000;

function active(r: DocumentRead): boolean {
  return r.state === "waiting" || r.state === "reading" || r.recognising || r.finding_facts;
}

/** Reading states of the shop's documents. Asks again every few seconds while any is still being read. */
export function useReads(version: number): Record<string, DocumentRead> {
  const [reads, setReads] = useState<Record<string, DocumentRead>>({});
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    api<{ items: Record<string, DocumentRead> }>("/documents/reads").then(
      (r) => {
        if (!live) return;
        setReads(r.items);
        if (Object.values(r.items).some(active)) timer = setTimeout(() => setTick((n) => n + 1), POLL_MS);
      },
      () => {
        if (live) timer = setTimeout(() => setTick((n) => n + 1), POLL_MS * 3);
      },
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [version, tick]);
  return reads;
}

/** The words for a document's reading state, and its type. */
export function readWords(read: DocumentRead | undefined): { status: string; type: string; typeMissing: boolean } {
  const t = messages().reading;
  if (!read) return { status: t.waiting, type: t.notYet, typeMissing: true };
  if (read.state === "unreadable") {
    return { status: t.unreadable(t.errors[read.error ?? ""] ?? t.errors.read_failed!), type: "", typeMissing: false };
  }
  const type = read.recognised_type ? t.types[read.recognised_type] ?? read.recognised_type : null;
  const status = read.state === "waiting" ? t.waiting
    : read.state === "reading" ? t.reading
    : read.recognising ? t.recognising
    : read.finding_facts ? t.findingFacts
    : read.truncated && read.read_pages !== null && read.pages !== null ? t.readPart(read.read_pages, read.pages)
    : t.read;
  return {
    status,
    type: type ?? (read.state === "read" && !read.recognising ? t.notRecognised : t.notYet),
    typeMissing: type === null,
  };
}

export function canShowText(read: DocumentRead | undefined): boolean {
  return read?.state === "read" && read.has_text;
}

/** The text the reader found, page by page. Shown as data: nothing in it is ever followed. */
export function ReadTextPanel({ asset, onClose }: { asset: Asset; onClose: () => void }) {
  const t = messages().reading;
  const close = messages().assets.close;
  const [found, setFound] = useState<ReadText | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    api<ReadText>(`/documents/${asset.file_id}/text`).then(
      (r) => live && setFound(r),
      (err: unknown) => live && setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
    return () => {
      live = false;
    };
  }, [asset.file_id, attempt]);

  return (
    <section className={`panel appear ${styles.form}`} aria-label={t.textTitle(asset.name)}>
      <div className={styles.row} style={{ justifyContent: "space-between" }}>
        <h3 className={styles.formTitle}>{t.textTitle(asset.name)}</h3>
        <button type="button" className="btn btn-outline" onClick={onClose}>{close}</button>
      </div>
      {error ? (
        <LoadError message={error} onRetry={() => { setError(""); setAttempt((n) => n + 1); }} />
      ) : !found ? (
        <Loading />
      ) : (
        <>
          <p className="quiet" style={{ margin: 0 }}>{t.asData}</p>
          {found.truncated && found.pages !== null && found.read_pages !== null && (
            <p className="quiet" style={{ margin: 0 }}>{t.truncated(found.read_pages, found.pages)}</p>
          )}
          {found.text_cut && <p className="quiet" style={{ margin: 0 }}>{t.textCut}</p>}
          {found.blocks.length === 0 ? (
            <p style={{ margin: 0 }}>{t.noText}</p>
          ) : (
            <div className={styles.readText}>
              {found.blocks.map((b, i) => (
                <div key={i}>
                  <p className="quiet" style={{ margin: 0, fontSize: 13 }}>
                    {b.to_page && b.to_page !== b.page ? t.pages(b.page, b.to_page) : t.page(b.page)}
                  </p>
                  <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{b.text}</p>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
