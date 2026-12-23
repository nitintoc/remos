"use client";

import { createContext, useContext } from "react";
import type { Me } from "@/lib/api";

export const SessionContext = createContext<Me | null>(null);

export function useSession(): Me {
  const me = useContext(SessionContext);
  if (!me) throw new Error("useSession outside the signed-in area");
  return me;
}
