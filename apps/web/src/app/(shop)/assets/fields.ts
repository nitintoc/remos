// Which fields each asset kind has, in the order of SPEC.md section 5.4.
// The server checks every value again; this only decides how fields are shown and entered.

export type FieldType = "text" | "number" | "whole" | "machines";
export type FieldDef = { key: string; type: FieldType };

export const KINDS = ["machine", "consumable_tool", "material", "person", "labour_rate", "document"] as const;
export type Kind = (typeof KINDS)[number];
export const EDITABLE: readonly Kind[] = ["machine", "consumable_tool", "material", "person", "labour_rate"];

export const FIELDS: Record<Kind, FieldDef[]> = {
  machine: [
    { key: "type", type: "text" },
    { key: "travel_x_mm", type: "number" },
    { key: "travel_y_mm", type: "number" },
    { key: "travel_z_mm", type: "number" },
    { key: "max_rpm", type: "whole" },
    { key: "rate_per_hour", type: "number" },
  ],
  consumable_tool: [
    { key: "material", type: "text" },
    { key: "diameter_mm", type: "number" },
    { key: "in_stock", type: "whole" },
    { key: "reorder_at", type: "whole" },
    { key: "price_each", type: "number" },
  ],
  material: [
    { key: "form", type: "text" },
    { key: "size_mm", type: "text" },
    { key: "in_stock", type: "number" },
    { key: "price_per_kg", type: "number" },
    { key: "density_g_cm3", type: "number" },
    { key: "supplier", type: "text" },
  ],
  person: [
    { key: "role", type: "text" },
    { key: "can_run", type: "machines" },
  ],
  labour_rate: [{ key: "rate_per_hour", type: "number" }],
  document: [],
};

/** Table columns: machines show the three travels in one column (section 5.4). */
export const COLUMNS: Record<Kind, string[]> = {
  machine: ["type", "travel", "max_rpm", "rate_per_hour"],
  consumable_tool: ["material", "diameter_mm", "in_stock", "reorder_at", "price_each"],
  material: ["form", "size_mm", "in_stock", "price_per_kg", "density_g_cm3", "supplier"],
  person: ["role", "can_run"],
  labour_rate: ["rate_per_hour"],
  document: ["recognised_type", "belongs_to", "status"],
};

/** "1.234,56", "1,234.56" and "95,5" become "1234.56" and "95.5". Anything else is sent as typed. */
export function normaliseNumber(typed: string): string {
  const s = typed.trim().replace(/[\s\u00a0'€]/g, "");
  if (!s) return "";
  const comma = s.lastIndexOf(",");
  const dot = s.lastIndexOf(".");
  if (comma >= 0 && dot >= 0) {
    return comma > dot ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  }
  if ((s.match(/,/g) ?? []).length === 1) return s.replace(",", ".");
  return s;
}
