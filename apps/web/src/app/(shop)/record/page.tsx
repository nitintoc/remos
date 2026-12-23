import RecordPage from "./view";

// The page loads its data in the browser after the session check, so navigation into it is
// not instant. Said here so Next does not validate it as instant (instant needs a server page).
export const instant = false;

export default function Page() {
  return <RecordPage />;
}
