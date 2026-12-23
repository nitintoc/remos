import type { Asset } from "@/lib/api";
import { messages } from "@/lib/i18n";
import type { FieldType } from "./fields";

/** A stored value as text. Empty values read "Missing" (SPEC.md section 5.4). */
export function formatValue(value: unknown, type: FieldType, machines: Asset[]): string {
  const t = messages();
  if (value == null || value === "") return t.common.missing;
  if (type === "machines") {
    const ids = value as string[];
    if (ids.length === 0) return t.common.missing;
    return ids.map((id) => machines.find((m) => m.lineage_id === id)?.name ?? "?").join(", ");
  }
  return String(value);
}

export function isMissing(value: unknown): boolean {
  return value == null || value === "" || (Array.isArray(value) && value.length === 0);
}

export function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
