// What the backend is doing now, over a bar that only moves when it reports a new step. "children" goes to the right of the text.

export default function Progress({ text = "Sending it to be checked", done = 0, children }) {
  return (
    <div className="progress" aria-live="off">
      <div className="now"><span>{text}</span>{children}</div>
      <div className="track" role="progressbar" aria-label="Progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow={done} aria-valuetext={`${text}, ${done}%`}>
        <i style={{ width: `${done}%` }} />
      </div>
      <p className="muted">{done}%</p>
    </div>
  );
}
