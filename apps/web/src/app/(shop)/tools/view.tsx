"use client";

// Tools (section 11.4): "Made in your shop" and "Built in". Testing, confirming and the switch
// for each tool arrive with the first real tool (M2 steps 5 and 6); until then the lists are
// empty and say so.
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type ToolList, type ToolSummary } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

function ToolRows({ items }: { items: ToolSummary[] }) {
  const t = messages();
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {items.map((tool) => (
        <li key={tool.lineage_id} style={{ padding: "16px 0", borderTop: "1px solid var(--line)" }}>
          <div style={{ fontSize: 18 }}>{tool.name}</div>
          <div className="quiet">
            {t.tools.version(tool.active_version ?? tool.latest_version)} · {t.tools.status[tool.status]}
          </div>
        </li>
      ))}
    </ul>
  );
}

export default function ToolsPage() {
  const t = messages();
  const [list, setList] = useState<ToolList | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<ToolList>("/tools").then(setList, (err: unknown) =>
      setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
  }, []);
  useEffect(load, [load]);

  function retry() {
    setError("");
    load();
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
        {list.own.length ? <ToolRows items={list.own} /> : <p className="quiet" style={{ margin: 0 }}>{t.tools.ownEmpty}</p>}
      </section>

      <section aria-labelledby="tools-builtin" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="tools-builtin">{t.tools.builtin}</h2>
        {list.builtin.length ? <ToolRows items={list.builtin} /> : <p className="quiet" style={{ margin: 0 }}>{t.tools.builtinEmpty}</p>}
      </section>
    </div>
  );
}
