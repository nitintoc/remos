"use client";

// A workflow the AI drafted from a description (SPEC 6.4, M3 step 7). Nothing exists yet: the
// sheet marks the agents and tools that are new, the person creates each one in its own form
// (an agent in the agent form, a tool through "Use AI" and the tool editor), and only then opens
// the workflow in the builder to save it. Saving there creates version 1, which is off.
import { useState } from "react";
import {
  ApiError,
  api,
  type AgentOptions,
  type ToolField,
  type WorkflowCatalog,
  type WorkflowDefinition,
  type WorkflowDraft,
  type WorkflowStep,
} from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { AgentForm } from "../agents/AgentForm";
import { CreateTool } from "../tools/CreateTool";
import { ToolEditor, type EditorStart } from "../tools/ToolEditor";

export const NEW = "new:";
// The draft and what was made from it, kept in the browser tab until the workflow is opened.
export type StoredDraft = { draft: WorkflowDraft; made: Record<string, { id: string; name: string }> };

type View =
  | { kind: "review" }
  | { kind: "agent"; ref: string; options: AgentOptions }
  | { kind: "tool"; ref: string }
  | { kind: "editor"; ref: string; start: EditorStart };

function fieldText(f: ToolField): string {
  return `${f.name} (${f.unit ? `${f.type}, ${f.unit}` : f.type})`;
}

// The definition with every "new:<ref>" replaced by the lineage id of what the person made.
export function withMade(stored: StoredDraft): WorkflowDefinition {
  const def = stored.draft.definition;
  return {
    ...def,
    steps: def.steps.map((s) =>
      s.uses?.startsWith(NEW) && stored.made[s.uses.slice(NEW.length)] ? { ...s, uses: stored.made[s.uses.slice(NEW.length)]!.id } : s,
    ),
  };
}

export function DraftReview({ stored, catalog, onChange, onOpen, onDiscard }: {
  stored: StoredDraft;
  catalog: WorkflowCatalog;
  onChange: (next: StoredDraft) => void;
  onOpen: () => void;
  onDiscard: () => void;
}) {
  const t = messages().workflows;
  const d = t.draft;
  const b = t.builder;
  const [view, setView] = useState<View>({ kind: "review" });
  const [error, setError] = useState("");
  const { draft, made } = stored;
  const items = [
    ...draft.new_agents.map((a) => ({ ref: a.ref, name: a.definition.name, kind: "agent" as const })),
    ...draft.new_tools.map((x) => ({ ref: x.ref, name: x.definition.name, kind: "tool" as const })),
  ];
  const left = items.filter((i) => !made[i.ref]).length;

  function done(ref: string, id: string, name: string) {
    onChange({ draft, made: { ...made, [ref]: { id, name } } });
    setView({ kind: "review" });
  }

  async function createAgent(ref: string) {
    setError("");
    try {
      const options = await api<AgentOptions>("/agents/options");
      setView({ kind: "agent", ref, options });
      window.scrollTo(0, 0);
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
  }

  function who(s: WorkflowStep): { name: string; isNew: boolean } {
    if (s.type === "person") return { name: t.step.person, isNew: false };
    if (s.type === "action") return { name: t.step.actions[s.uses ?? ""] ?? "–", isNew: false };
    if (s.uses?.startsWith(NEW)) {
      const ref = s.uses.slice(NEW.length);
      const item = items.find((i) => i.ref === ref);
      return { name: made[ref]?.name ?? item?.name ?? "–", isNew: true };
    }
    const list = s.type === "tool" ? catalog.tools : catalog.agents;
    return { name: list.find((x) => x.lineage_id === s.uses)?.name ?? "–", isNew: false };
  }

  if (view.kind === "agent") {
    const a = draft.new_agents.find((x) => x.ref === view.ref)!;
    return <AgentForm start={{ definition: a.definition }} options={view.options}
      onSaved={(saved) => done(view.ref, saved.lineage_id, a.definition.name)} onCancel={() => setView({ kind: "review" })} />;
  }
  if (view.kind === "tool") {
    const x = draft.new_tools.find((y) => y.ref === view.ref)!.definition;
    const text = d.toolText(x.name, x.description, x.inputs.map(fieldText).join(", "), x.outputs.map(fieldText).join(", "));
    return <CreateTool initialDescription={text} onStart={(start) => setView({ kind: "editor", ref: view.ref, start })}
      onBack={() => setView({ kind: "review" })} />;
  }
  if (view.kind === "editor") {
    return <ToolEditor start={view.start} onSaved={(saved) => done(view.ref, saved.lineage_id, view.start.name)}
      onCancel={() => setView({ kind: "review" })} />;
  }

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 24, maxWidth: 960 }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <h1 style={{ margin: 0 }}>{d.title}: {draft.name}</h1>
        <p className="quiet" style={{ margin: 0, maxWidth: 680 }}>{d.lead}</p>
      </div>

      <section aria-labelledby="draft-sheet" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="draft-sheet" style={{ fontSize: 18, margin: 0 }}>{b.sheet}</h2>
        <div style={{ overflowX: "auto", border: "1px solid var(--line)", borderRadius: "var(--r-panel)" }}>
          <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 520 }}>
            <thead>
              <tr className="quiet" style={{ textAlign: "left" }}>
                <th style={{ padding: "10px 12px", width: 70 }}>{b.op}</th>
                <th style={{ padding: "10px 12px" }}>{b.stepName}</th>
                <th style={{ padding: "10px 12px" }}>{b.who}</th>
                <th style={{ padding: "10px 12px", width: 90 }}></th>
              </tr>
            </thead>
            <tbody>
              {draft.definition.steps.map((s) => {
                const w = who(s);
                return (
                  <tr key={s.key} style={{ borderTop: "1px solid var(--line)" }}>
                    <td style={{ padding: "10px 12px", fontVariantNumeric: "tabular-nums" }}>{s.op}</td>
                    <td style={{ padding: "10px 12px" }}>{s.name}</td>
                    <td style={{ padding: "10px 12px" }}>
                      {w.name}
                      {w.isNew && <>{" "}<span className="chip" style={{ marginLeft: 4 }}>{d.new}</span></>}
                    </td>
                    <td style={{ padding: "10px 12px" }}><span className="chip">{b.tag[s.type]}</span></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {items.length > 0 && (
        <section aria-labelledby="draft-new" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <h2 id="draft-new" style={{ fontSize: 18, margin: 0 }}>{d.toCreate}</h2>
          <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 10 }}>
            {items.map((i) => (
              <li key={i.ref} className="panel" style={{ padding: 16, display: "flex", gap: 12, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
                <span>{i.kind === "agent" ? d.agent(made[i.ref]?.name ?? i.name) : d.tool(made[i.ref]?.name ?? i.name)}</span>
                {made[i.ref] ? (
                  <span className="quiet">{d.created}</span>
                ) : (
                  <button type="button" className="btn btn-outline" aria-label={d.createLabel(i.name)}
                    onClick={() => (i.kind === "agent" ? void createAgent(i.ref) : setView({ kind: "tool", ref: i.ref }))}>
                    {d.create}
                  </button>
                )}
              </li>
            ))}
          </ul>
          {left === 0 && <p role="status" className="quiet" style={{ margin: 0 }}>{d.allCreated}</p>}
        </section>
      )}

      {error && <p role="alert" className="error" style={{ margin: 0 }}>{error}</p>}
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" className="btn btn-main" disabled={left > 0} onClick={onOpen}>{left > 0 ? d.createFirst : d.open}</button>
        <button type="button" className="btn btn-link" onClick={onDiscard}>{d.discard}</button>
      </div>
    </div>
  );
}
