import { NotBuilt } from "@/components/States";
import { messages } from "@/lib/i18n";

// Not built yet; no data, so nothing to wait for, but it renders inside the client layout.
export const instant = false;

export default function Page() {
  return <NotBuilt title={messages().nav.connectors} milestone="4" />;
}
