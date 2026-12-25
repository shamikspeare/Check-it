// A button that opens the text under it. Both are pink frosted glass.

export default function Dropdown({ label, children }) {
  return (
    <details>
      <summary className="glass">
        {label}
        <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" /></svg>
      </summary>
      <div className="glass"><div className="text">{children}</div></div>
    </details>
  );
}
