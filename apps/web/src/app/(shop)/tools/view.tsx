"use client";

// Tools (section 11.4): "Made in your shop" and "Built in". Each tool has a switch; it moves only
// after a person confirmed a test of the newest version (section 9.4). Creating tools arrives in
// M2 step 5; until then that button is disabled and says so.
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type ToolList, type ToolSummary } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { ToolPanel } from "./ToolPanel";

type Reload = () => Promise<void>;

function ToolRow({ tool, onChanged }: { tool: ToolSummary; onChanged: Reload }) {
  const t = messages();
  const [open, setOpen] = useState(false);
  // While saving, the switch shows where it is going; if saving fails it moves back and says why.
  const [moving, setMoving] = useState<boolean | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const on = moving ?? tool.active_version !== null;
  const canSwitchOn = tool.status === "tested" || tool.status === "changed";
  const noteId = `tool-note-${tool.lineage_id}`;

  async function toggle(value: boolean) {
    setMoving(value);
    setNote(null);
    try {
      if (value) await api(`/tools/${tool.lineage_id}/active`, { method: "PUT", body: { version: tool.latest_version } });
      else await api(`/tools/${tool.lineage_id}/active`, { method: "DELETE" });
      setNote({ text: value ? t.tools.switchedOn(tool.name) : t.tools.switchedOff(tool.name), bad: false });
      await onChanged();
    } catch (err) {
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    } finally {
      setMoving(null);
    }
  }

  return (
    <li style={{ padding: "16px 0", borderTop: "1px solid var(--line)", display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "flex", gap: 16, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 0, flex: "1 1 320px" }}>
          <div style={{ fontSize: 18 }}>{tool.name}</div>
          {tool.description && <div className="quiet">{tool.description}</div>}
          <div className="quiet" id={noteId}>
            {t.tools.version(tool.active_version ?? tool.latest_version)} · {t.tools.status[tool.status]}
          </div>
        </div>
        <div style={{ display: "flex", gap: 16, alignItems: "center" }}>
          <label style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <input type="checkbox" role="switch" checked={on} aria-describedby={noteId}
              disabled={moving !== null || (!on && !canSwitchOn)} onChange={(e) => void toggle(e.target.checked)}
              style={{ width: 22, height: 22 }} />
            <span className="sr-only">{t.tools.switchLabel(tool.name)}</span>
            <span aria-hidden="true">{on ? t.tools.on : t.tools.off}</span>
          </label>
          <button type="button" className="btn btn-outline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? t.tools.close : t.tools.open}
          </button>
        </div>
      </div>
      {tool.active_version === null && !canSwitchOn && <p className="quiet" style={{ margin: 0 }}>{t.tools.switchNeedsTest}</p>}
      <p role="status" className={note?.bad ? "error" : "quiet"} style={{ margin: 0, minHeight: note ? undefined : 0 }}>{note?.text}</p>
      {open && <ToolPanel tool={tool} onChanged={() => void onChanged()} />}
    </li>
  );
}

function ToolRows({ items, onChanged }: { items: ToolSummary[]; onChanged: Reload }) {
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {items.map((tool) => <ToolRow key={tool.lineage_id} tool={tool} onChanged={onChanged} />)}
    </ul>
  );
}

export default function ToolsPage() {
  const t = messages();
  const [list, setList] = useState<ToolList | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(
    () =>
      api<ToolList>("/tools").then(setList, (err: unknown) =>
        setError(errorText(err instanceof ApiError ? err.code : "unknown")),
      ),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  function retry() {
    setError("");
    void load();
  }

  if (error) return <LoadError message={error} onRetry={retry} />;
  if (!list) return <Loading />;

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 40, maxWidth: 860 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, justifyContent: "space-between" }}>
        <h1>{t.tools.title}</h1>
        <button type="button" className="btn btn-main" disabled aria-describedby="tools-create-note">{t.tools.create}</button>
      </div>
      <p id="tools-create-note" className="quiet" style={{ margin: "-28px 0 0" }}>{t.tools.createLater}</p>

      <section aria-labelledby="tools-own" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="tools-own">{t.tools.own}</h2>
        {list.own.length ? <ToolRows items={list.own} onChanged={load} /> : <p className="quiet" style={{ margin: 0 }}>{t.tools.ownEmpty}</p>}
      </section>

      <section aria-labelledby="tools-builtin" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="tools-builtin">{t.tools.builtin}</h2>
        {list.builtin.length ? <ToolRows items={list.builtin} onChanged={load} /> : <p className="quiet" style={{ margin: 0 }}>{t.tools.builtinEmpty}</p>}
      </section>
    </div>
  );
}
