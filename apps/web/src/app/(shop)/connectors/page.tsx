"use client";

import { NotBuilt } from "@/components/States";
import { messages } from "@/lib/i18n";

export default function Page() {
  return <NotBuilt title={messages().nav.connectors} milestone="4" />;
}
