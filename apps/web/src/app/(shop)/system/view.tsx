"use client";

import { useSession } from "@/components/session";
import { NoPermission, NotBuilt } from "@/components/States";
import { messages } from "@/lib/i18n";

// Only for owners (section 11.4). The server will enforce this when the page gets data (M5).
export default function SystemPage() {
  const me = useSession();
  if (me.user.role !== "owner") return <NoPermission />;
  return <NotBuilt title={messages().nav.system} milestone="5" />;
}
