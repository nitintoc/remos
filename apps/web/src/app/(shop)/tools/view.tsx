"use client";

// Tools (section 11.4): "Made in your shop" and "Built in". Each tool has a switch; it moves only
// after a person confirmed a test of the newest version (section 9.4). "Create tool" and "Edit"
// open in-page states: the choice page, the AI working screen and the editor.
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type SavedTool, type ToolList, type ToolSummary, type ToolVersionDetail } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { CreateTool } from "./CreateTool";
import { ToolEditor, rowFrom, type EditorStart } from "./ToolEditor";
import { ToolPanel } from "./ToolPanel";

type Reload = () => Promise<void>;

type RowProps = { tool: ToolSummary; onChanged: Reload; startOpen: boolean; onEdit?: (tool: ToolSummary) => Promise<string> };

function ToolRow({ tool, onChanged, startOpen, onEdit }: RowProps) {
  const t = messages();
  const [open, setOpen] = useState(startOpen);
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
          {onEdit && (
            <button type="button" className="btn btn-link" aria-label={t.tools.editLabel(tool.name)}
              onClick={() => void onEdit(tool).then((problem) => problem && setNote({ text: problem, bad: true }))}>
              {t.tools.edit}
            </button>
          )}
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

function ToolRows({ items, onChanged, openId, onEdit }: {
  items: ToolSummary[]; onChanged: Reload; openId: string | null; onEdit?: RowProps["onEdit"];
}) {
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {items.map((tool) => (
        <ToolRow key={tool.lineage_id} tool={tool} onChanged={onChanged} startOpen={tool.lineage_id === openId} onEdit={onEdit} />
      ))}
    </ul>
  );
}

export default function ToolsPage() {
  const t = messages();
  const [list, setList] = useState<ToolList | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<"list" | "pick" | EditorStart>("list");
  const [openId, setOpenId] = useState<string | null>(null);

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

  // Edit loads the newest version; saving it creates the next version, which starts untested.
  async function edit(tool: ToolSummary): Promise<string> {
    try {
      const d = await api<ToolVersionDetail>(`/tools/versions/${tool.latest_id}`);
      setView({
        mode: "edit",
        name: d.definition.name,
        description: d.definition.description,
        inputs: d.definition.inputs.map(rowFrom),
        outputs: d.definition.outputs.map(rowFrom),
        code: d.code ?? "",
        lineageId: d.lineage_id,
        baseVersion: d.version,
      });
      window.scrollTo(0, 0);
      return "";
    } catch (err) {
      return errorText(err instanceof ApiError ? err.code : "unknown");
    }
  }

  async function saved(tool: SavedTool) {
    setOpenId(tool.lineage_id);
    await load();
    setView("list");
    window.scrollTo(0, 0);
  }

  if (error) return <LoadError message={error} onRetry={retry} />;
  if (!list) return <Loading />;
  if (view === "pick") return <CreateTool onStart={setView} onBack={() => setView("list")} />;
  if (view !== "list") return <ToolEditor key={view.lineageId ?? view.mode} start={view} onSaved={(s) => void saved(s)} onCancel={() => setView("list")} />;

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 40, maxWidth: 860 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, justifyContent: "space-between" }}>
        <h1>{t.tools.title}</h1>
        <button type="button" className="btn btn-main" onClick={() => setView("pick")}>{t.tools.create}</button>
      </div>
      <p className="quiet" style={{ margin: "-28px 0 0", maxWidth: 640 }}>{t.tools.intro}</p>

      <section aria-labelledby="tools-own" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="tools-own">{t.tools.own}</h2>
        {list.own.length ? <ToolRows items={list.own} onChanged={load} openId={openId} onEdit={edit} /> : <p className="quiet" style={{ margin: 0 }}>{t.tools.ownEmpty}</p>}
      </section>

      <section aria-labelledby="tools-builtin" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="tools-builtin">{t.tools.builtin}</h2>
        {list.builtin.length ? <ToolRows items={list.builtin} onChanged={load} openId={openId} /> : <p className="quiet" style={{ margin: 0 }}>{t.tools.builtinEmpty}</p>}
      </section>
    </div>
  );
}
