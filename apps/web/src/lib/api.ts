// Calls to the Rem Foundry API. The browser sends the session cookie itself;
// it is HttpOnly, so scripts never see it.

export type FieldError = { field: string; code: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    public fields: FieldError[] = [],
    public details: Record<string, string> = {},
  ) {
    super(code);
  }
}

export async function api<T>(
  path: string,
  init: { method?: string; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: init.method ?? "GET",
      credentials: "same-origin",
      headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      cache: "no-store",
      signal: init.signal,
    });
  } catch {
    // Aborting closes the connection; the server notices and stops the AI (Cancel button).
    throw new ApiError(0, init.signal?.aborted ? "cancelled" : "network");
  }
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data as { error?: { code?: string; fields?: FieldError[] } & Record<string, unknown> } | null)?.error;
    // No error body from a 5xx means the API itself is not answering (the proxy replied).
    const fallback = res.status >= 500 ? "network" : "unknown";
    const details: Record<string, string> = {};
    for (const [k, v] of Object.entries(err ?? {})) if (typeof v === "string" && k !== "code") details[k] = v;
    throw new ApiError(res.status, err?.code ?? fallback, err?.fields ?? [], details);
  }
  return data as T;
}

export type Me = {
  user: { id: string; name: string; role: "owner" | "estimator" | "purchasing" | "member" };
  shop: { id: string; name: string };
  shop_details?: { name: string; work_description: string; biggest_time_loss: string; machine_count: number };
};

/** Sends one file as it is. The name travels in a header; the server never uses it as a path. */
export async function uploadFile<T>(file: File): Promise<T> {
  let res: Response;
  try {
    res = await fetch("/api/files", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-File-Name": encodeURIComponent(file.name), "Content-Type": file.type || "application/octet-stream" },
      body: file,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data as { error?: { code?: string } } | null)?.error;
    throw new ApiError(res.status, err?.code ?? (res.status >= 500 ? "network" : "unknown"));
  }
  return data as T;
}

export type Actor = { type: string; name: string };

export type Asset = {
  id: string;
  lineage_id: string;
  revision: number;
  kind: string;
  name: string;
  data: Record<string, unknown>;
  file_id: string | null;
  archived: boolean;
  created_at: string;
  created_by: Actor;
  flags: string[];
  /** Where a search matched in a document's read text (only when searching). */
  match?: { page: number; to_page: number | null; snippet: string } | null;
};

export type PasteCell = { column: string; code: string };
export type PastePreview = {
  columns: { header: string; field: string | null }[];
  rows: { row: number; values: Record<string, unknown>; errors: PasteCell[] }[];
  problems: { code: string }[];
  ignored_columns: string[];
  ok: boolean;
};

export type Wage = { id: string; person_lineage_id: string; amount_per_hour: string; valid_from: string };

export type RecordRef = {
  type: string;
  id: string;
  title: string;
  created_at: string;
  kind?: string;
  revision?: number;
  lineage_id?: string;
};
export type RecordEntry = RecordRef & { based_on: RecordRef[]; used_by: RecordRef[]; out_of_date: boolean; because: string[]; because_entries: RecordRef[] };
export type OutOfDate = RecordRef & { because: string[] };

export type AiStatus = {
  local: { state: "ready" | "loading" | "not_running" | "not_installed"; model: string; runs_on: string };
  providers: string[];
  default_provider: string;
  keep_files_inside: boolean;
  intro_seen: boolean;
  waiting: number;
};
export type AiTestAnswer = { answer: string; provider: string; model: string; seconds: number };

export type ToolSummary = {
  lineage_id: string;
  latest_id: string;
  latest_version: number;
  active_version: number | null;
  name: string;
  description: string;
  origin: "builtin" | "ai" | "python";
  status: "untested" | "tested" | "on" | "changed";
};
export type ToolList = { own: ToolSummary[]; builtin: ToolSummary[] };

export type ToolColumn = { name: string; label: string; type: "number" | "text" | "yes_no"; unit: string | null };
export type ToolField = {
  name: string;
  label: string;
  type: "number" | "text" | "yes_no" | "list" | "table" | "cad_file" | "drawing" | "asset";
  unit: string | null;
  items: "number" | "text" | null;
  columns: ToolColumn[] | null;
  kind?: string | null;
};
export type ToolVersionDetail = {
  id: string;
  lineage_id: string;
  version: number;
  origin: ToolSummary["origin"];
  definition: { name: string; description: string; inputs: ToolField[]; outputs: ToolField[] };
  code: string | null;
};
export type ToolResult = {
  tool: { lineage_id: string; version: number; name: string };
  outputs: Record<string, unknown>;
  warnings: string[];
  confidence: number | null;
  source_revisions: string[];
  mismatches?: string[];
};

export type SuggestedField = { name: string; label: string; type: string; unit: string | null };
export type ScriptRead = { inputs: SuggestedField[]; outputs: SuggestedField[]; problems: FieldError[] };
export type ToolDraft = { definition: ToolVersionDetail["definition"]; code: string; problems: FieldError[] };
export type SavedTool = { id: string; lineage_id: string; version: number; origin: string };

export type StepInput = string | { value: string | number | boolean | (string | number)[] } | { person: string };
export type WorkflowStep = {
  key: string;
  op: number;
  name: string;
  type: "tool" | "agent" | "person" | "action";
  uses?: string | null;
  in: Record<string, StepInput>;
  ask: "always" | "unsure" | "never";
  instruction?: string;
  context?: string[];
  outputs?: ToolField[];
};
export type WorkflowDefinition = { schema: 1; trigger: { type: "request" | "email_received" }; steps: WorkflowStep[] };
export type WorkflowProblem = { field: string; code: string; blocks: "save" | "switch_on" };
export type WorkflowSummary = {
  lineage_id: string;
  latest_id: string;
  latest_version: number;
  active_version: number | null;
  name: string;
  steps: number;
  trigger: string;
  status: "on" | "off" | "changed";
};
export type WorkflowCatalog = {
  tools: { lineage_id: string; name: string; on: boolean; inputs: ToolField[]; outputs: ToolField[] }[];
  agents: { lineage_id: string; name: string; on: boolean; outputs: ToolField[]; asset_kinds: string[] }[];
  trigger_fields: ToolField[];
  actions: Record<string, ToolField[]>;
  asset_fields: Record<string, ToolField[]>;
  email_connected: boolean;
};
export type WorkflowVersionDetail = {
  id: string; lineage_id: string; version: number; name: string;
  definition: WorkflowDefinition; problems: WorkflowProblem[]; created_at: string;
};
export type SavedWorkflow = { id: string; lineage_id: string; version: number };

export type RunStatus = "queued" | "running" | "waiting" | "done" | "failed" | "cancelled";
export type RunSummary = {
  id: string; mode: "live" | "test"; status: RunStatus; error_code: string | null;
  created_at: string; finished_at: string | null; version: number; subject: string | null; sender: string | null;
};
export type RunStep = {
  key: string; op: number; name: string; type: WorkflowStep["type"]; id: string | null;
  status: "running" | "waiting" | "done" | "failed" | null;
  results: Record<string, unknown> | null; phase: string | null; question_id: string | null; action_id: string | null;
  problems: string[]; reason: string; warnings: string[]; error: string | null; error_detail: string;
  changed_by_person: string[]; outputs: ToolField[]; model: string | null;
};
export type RunDetail = {
  id: string; mode: "live" | "test"; status: RunStatus; error_code: string | null; error_detail: string;
  created_at: string; finished_at: string | null; replaces_run_id: string | null; due_at: string | null;
  workflow: { lineage_id: string; version: number; name: string };
  request: { text: string | null; sender: string | null; subject: string | null; cad_file: string | null } | null;
  steps: RunStep[];
};
export type QuestionField = ToolField & { value: unknown; choices?: { value: string; label: string }[] };
export type QuestionForm = {
  run_id: string; question_id: string | null; mode: "live" | "test"; step: string; step_key: string; type: WorkflowStep["type"];
  phase: "inputs" | "person" | "review" | null; fields: QuestionField[];
  reason: string; question: string; problems: string[]; model: string | null;
};

// Home (SPEC 11.4) and the review screen (decision 0025).
export type ShownValue = { label: string; value: string | null; rows?: number; yes_no?: boolean };
export type DecisionItem = {
  id: string; at: string; title: string; decision: ShownValue[];
  who: { name: string; type: string }; reason: string;
  based_on: { type: string; id: string; name: string; kind: string | null }[];
  came_of: { kind: "replaced"; who: string; reason: string } | { kind: "run"; status: RunStatus | null };
  run_id: string | null; workflow: string | null;
};
export type ActionItem = {
  id: string; at: string; kind: string; title: string; status: string; workflow: string | null; run_id: string | null;
  proposed_by: string | null; approved_by: string | null; rejected_by: string | null; carried_out_by: string | null; who: string | null;
};
export type Page<T> = { items: T[]; next: string | null };
export type HomeOverview = {
  running_shop: boolean; approvals_waiting: number; waiting_for_you: number;
  running: { run_id: string; workflow: string; status: RunStatus; started_at: string; subject: string | null }[];
  due: { run_id: string; workflow: string; status: RunStatus; due_at: string; subject: string | null }[];
  reorder: { id: string; name: string; in_stock: unknown; reorder_at: unknown }[];
  activity: { day: string; count: number }[];
  latest: ((DecisionItem & { type: "decision" }) | (ActionItem & { type: "action" }))[];
};
export type PreviewResult = {
  results: { key: string; name: string; tool: string; outputs: ToolField[]; values: Record<string, unknown>; warnings: string[] }[];
  stopped: { key: string; name: string; why: string } | null;
};
export type PartHole = { diameter_mm: number; depth_mm: number; through: boolean; count: number; ranges: [number, number][] };
export type PartView = { positions: number[]; index: number[]; holes: PartHole[] };

export type AgentAsk = "always" | "unsure" | "never";
export type AgentDefinition = {
  name: string;
  job: string;
  tools: string[];
  asset_kinds: string[];
  outputs: ToolField[];
  ask: AgentAsk;
  provider: string | null;
};
export type AgentSummary = {
  lineage_id: string;
  latest_id: string;
  latest_version: number;
  active_version: number | null;
  name: string;
  job: string;
  provider: string | null;
  status: "on" | "off" | "changed";
};
export type AgentOptions = {
  tools: { lineage_id: string; name: string; status: ToolSummary["status"]; reads_files: boolean }[];
  asset_kinds: string[];
  providers: string[];
  default_provider: string;
};
export type AgentVersionDetail = { id: string; lineage_id: string; version: number; definition: AgentDefinition; created_at: string };
export type SavedAgent = { id: string; lineage_id: string; version: number };
export type WorkflowDraft = {
  name: string;
  definition: WorkflowDefinition;
  new_agents: { ref: string; definition: AgentDefinition }[];
  new_tools: { ref: string; definition: ToolVersionDetail["definition"] }[];
  problems: WorkflowProblem[];
};
export type AgentTryInput = { name: string; value: string | number | boolean; unit: string | null; from_document: boolean };
export type AgentResult = {
  outputs: Record<string, unknown> | null;
  reason: string;
  based_on: string[];
  question: string;
  problems: string[];
  asks_person: boolean;
  tool_calls: { key: string; tool: string; version: number; inputs: Record<string, unknown>; outputs: Record<string, unknown> | null; error: string | null }[];
  provider: string;
  model: string;
};
