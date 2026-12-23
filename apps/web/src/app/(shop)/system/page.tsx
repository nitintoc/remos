import SystemPage from "./view";

// Owners only: the check needs the session, which is known in the browser only.
export const instant = false;

export default function Page() {
  return <SystemPage />;
}
