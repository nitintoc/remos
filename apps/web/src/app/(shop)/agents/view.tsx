"use client";

// Agents (section 11.4): starts empty with "No agents yet". Each agent is a card with its job,
// which AI it uses, a switch and "Try it". An agent needs no test before it is switched on
// (decision 0022): every answer is checked by the app, and asks a person when it fails a check.
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type AgentOptions, type AgentSummary, type AgentVersionDetail, type SavedAgent } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { AgentForm, type FormStart } from "./AgentForm";
import { TryAgent } from "./TryAgent";

function aiName(provider: string | null, options: AgentOptions): string {
  const t = messages();
  const name = (p: string) => (p === "local" ? t.outside.thisComputer : (t.outside.names[p] ?? p));
  return provider === null ? `${t.agents.shopDefault} (${name(options.default_provider)})` : name(provider);
}

function AgentCard({ agent, options, onChanged, onEdit, startOpen }: {
  agent: AgentSummary; options: AgentOptions; onChanged: () => Promise<void>;
  onEdit: (agent: AgentSummary) => Promise<string>; startOpen: boolean;
}) {
  const t = messages();
  const [open, setOpen] = useState(startOpen);
  const [moving, setMoving] = useState<boolean | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const on = moving ?? agent.active_version !== null;
  const noteId = `agent-note-${agent.lineage_id}`;

  async function toggle(value: boolean) {
    setMoving(value);
    setNote(null);
    try {
      if (value) await api(`/agents/${agent.lineage_id}/active`, { method: "PUT", body: { version: agent.latest_version } });
      else await api(`/agents/${agent.lineage_id}/active`, { method: "DELETE" });
      setNote({ text: value ? t.agents.switchedOn(agent.name) : t.agents.switchedOff(agent.name), bad: false });
      await onChanged();
    } catch (err) {
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    } finally {
      setMoving(null);
    }
  }

  return (
    <li className="panel" style={{ padding: 20, display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "flex", gap: 16, alignItems: "flex-start", justifyContent: "space-between", flexWrap: "wrap" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0, flex: "1 1 320px" }}>
          <h2 style={{ fontSize: 20, margin: 0 }}>{agent.name}</h2>
          <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{agent.job}</p>
          <p className="quiet" style={{ margin: 0 }} id={noteId}>
            {t.agents.version(agent.active_version ?? agent.latest_version)} · {t.agents.status[agent.status]} · {t.agents.usesAi(aiName(agent.provider, options))}
          </p>
        </div>
        <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
          <button type="button" className="btn btn-link" aria-label={t.agents.editLabel(agent.name)}
            onClick={() => void onEdit(agent).then((problem) => problem && setNote({ text: problem, bad: true }))}>
            {t.agents.edit}
          </button>
          <label style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <input type="checkbox" role="switch" checked={on} aria-describedby={noteId} disabled={moving !== null}
              onChange={(e) => void toggle(e.target.checked)} style={{ width: 22, height: 22 }} />
            <span className="sr-only">{t.agents.switchLabel(agent.name)}</span>
            <span aria-hidden="true">{on ? t.agents.on : t.agents.off}</span>
          </label>
          <button type="button" className="btn btn-outline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? t.agents.close : t.agents.tryIt}
          </button>
        </div>
      </div>
      <p role="status" className={note?.bad ? "error" : "quiet"} style={{ margin: 0, minHeight: note ? undefined : 0 }}>{note?.text}</p>
      {open && <TryAgent agentId={agent.latest_id} />}
    </li>
  );
}

export default function AgentsPage() {
  const t = messages();
  const [items, setItems] = useState<AgentSummary[] | null>(null);
  const [options, setOptions] = useState<AgentOptions | null>(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState<FormStart | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  const load = useCallback(
    () =>
      Promise.all([api<{ items: AgentSummary[] }>("/agents"), api<AgentOptions>("/agents/options")]).then(
        ([list, opts]) => {
          setItems(list.items);
          setOptions(opts);
        },
        (err: unknown) => setError(errorText(err instanceof ApiError ? err.code : "unknown")),
      ),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  async function edit(agent: AgentSummary): Promise<string> {
    try {
      const d = await api<AgentVersionDetail>(`/agents/versions/${agent.latest_id}`);
      setForm({ definition: d.definition, lineageId: d.lineage_id, baseVersion: d.version });
      window.scrollTo(0, 0);
      return "";
    } catch (err) {
      return errorText(err instanceof ApiError ? err.code : "unknown");
    }
  }

  async function saved(agent: SavedAgent) {
    setOpenId(agent.lineage_id);
    await load();
    setForm(null);
    window.scrollTo(0, 0);
  }

  if (error) return <LoadError message={error} onRetry={() => { setError(""); void load(); }} />;
  if (!items || !options) return <Loading />;
  if (form) {
    return <AgentForm key={form.lineageId ?? "new"} start={form} options={options} onSaved={(a) => void saved(a)} onCancel={() => setForm(null)} />;
  }

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 32, maxWidth: 860 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, justifyContent: "space-between" }}>
        <h1>{t.agents.title}</h1>
        <button type="button" className="btn btn-main" onClick={() => setForm({ definition: null })}>{t.agents.create}</button>
      </div>
      <p className="quiet" style={{ margin: "-20px 0 0", maxWidth: 640 }}>{t.agents.intro}</p>
      {items.length === 0 ? (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <p style={{ margin: 0, fontSize: 20 }}>{t.agents.empty}</p>
          <p className="quiet" style={{ margin: 0, maxWidth: 560 }}>{t.agents.emptyLead}</p>
        </div>
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 16 }}>
          {items.map((a) => (
            <AgentCard key={a.lineage_id} agent={a} options={options} onChanged={load} onEdit={edit} startOpen={a.lineage_id === openId} />
          ))}
        </ul>
      )}
    </div>
  );
}
