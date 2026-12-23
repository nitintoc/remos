// Small ring for ordinary loading and running workflows (section 11.2).
export function Ring({ size = 20, label }: { size?: number; label?: string }) {
  return (
    <svg role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true}
      width={size} height={size} viewBox="0 0 24 24" style={{ flex: "0 0 auto" }}>
      <circle cx="12" cy="12" r="9" fill="none" stroke="#3A3A42" strokeWidth="2.5" />
      <circle cx="12" cy="12" r="9" fill="none" stroke="#FF4DC4" strokeWidth="2.5" strokeLinecap="round"
        pathLength={1} strokeDasharray="0.28 0.72" style={{ animation: "trace 1.1s linear infinite" }} />
    </svg>
  );
}
