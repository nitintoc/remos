import { en, type Messages } from "./en";

// One language for now. When German arrives, choose by the shop's or user's setting.
export function messages(): Messages {
  return en;
}

export function errorText(code: string): string {
  return en.errors[code] ?? en.errors.unknown;
}
