// The screens between pressing a button and seeing the result.

import { useEffect, useState } from "react";
import Progress from "../report/Progress.jsx";

function useSeconds(since) {
  const seconds = () => Math.max(0, Math.floor((Date.now() - since) / 1000));
  const [now, setNow] = useState(seconds);
  useEffect(() => {
    setNow(seconds());
    const ticker = setInterval(() => setNow(seconds()), 250);
    return () => clearInterval(ticker);
  }, [since]);
  return now;
}

const Clock = ({ seconds, small }) => (
  <span className={small ? "time small" : "time"} aria-live="off">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}</span>
);

// Decoration, not the real sound: each line moves between its own two heights at its own pace.
const WAVE = Array.from({ length: 44 }, (_, i) => {
  const high = 0.25 + 0.7 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.45));
  return { "--low": (high * 0.25).toFixed(2), "--high": high.toFixed(2), "--pace": `${(0.5 + ((i * 7) % 11) / 16).toFixed(2)}s` };
});

export function Listening({ since, minSeconds, maxSeconds, onStop, onCancel }) {
  const seconds = useSeconds(since);
  return (
    <section className="stage">
      <div className="card">
        <div className="live"><Clock seconds={seconds} /><span className="muted">of {Math.floor(maxSeconds / 60)}:{String(maxSeconds % 60).padStart(2, "0")}</span></div>
        <div className="wave" aria-hidden="true">{WAVE.map((style, i) => <i key={i} style={style} />)}</div>
        <div className="track"><i style={{ width: `${Math.min(100, (seconds / maxSeconds) * 100)}%` }} /></div>
        <p className="muted">{seconds < minSeconds ? `Keep playing. ${minSeconds} seconds is the minimum.` : "You can stop whenever the claim has been said."}</p>
      </div>
      <button className="main pink" onClick={onStop}>Stop and check</button>
      <button className="main quiet" onClick={onCancel}>Cancel</button>
    </section>
  );
}

export const Snipping = ({ onCancel }) => (
  <section className="stage">
    <p className="muted">Drag a box around the headline or post on the page.</p>
    <button className="main yellow" onClick={onCancel}>Cancel</button>
  </section>
);

export const Checking = ({ since, text, done, onCancel }) => (
  <section className="stage">
    <div className="card"><Progress text={text} done={done}><Clock seconds={useSeconds(since)} small /></Progress></div>
    <button className="main quiet" onClick={onCancel}>Cancel</button>
  </section>
);

export const Failed = ({ message, onRetry }) => (
  <section className="stage">
    <div className="card failed">
      <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5" /><path d="M8 4.5V9M8 11.5v.01" /></svg>
      <p>{message}</p>
    </div>
    <button className="main pink" onClick={onRetry}>Try again</button>
  </section>
);
