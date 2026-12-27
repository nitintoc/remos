import AgentsPage from "./view";

// The list comes from the API in the browser; nothing to prerender.
export const instant = false;

export default function Page() {
  return <AgentsPage />;
}
