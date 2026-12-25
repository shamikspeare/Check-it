// How a result is shown, in both the side panel and the dashboard. The styles differ, so each has its own CSS.

import { useId } from "react";

export const RAW = { voice: "What the video said", screenshot: "Text read from the snip", link: "Article text" };
export const STANCE = { support: "Supports", refute: "Disputes", neutral: "Not mentioned" };
export const VERDICTS = { true: "Likely true", mixed: "Mixed evidence", false: "Likely false", unproven: "Not enough evidence" };

export const pct = (x) => (x === null ? "–" : `${Math.round(x * 100)}%`);
export const verdict = (truth) => (truth === null ? "unproven" : truth >= 0.7 ? "true" : truth <= 0.3 ? "false" : "mixed");
export const truthColor = (t) => (t === null ? undefined : `hsl(${Math.round(t * 135)} 70% var(--tone))`); // red at 0, green at 1

export const outletsThat = (stance, fact) => new Set(fact.votes.filter((v) => v.verdict === stance).map((v) => v.outlet)).size;

export const Link = ({ url, children }) => (/^https?:\/\//.test(url) ? <a href={url} target="_blank" rel="noopener">{children}</a> : children);

export function Ring({ truth }) {
  const length = 2 * Math.PI * 52;
  const color = truthColor(truth);
  return (
    <div className="ring">
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r="52" />
        {truth !== null && <circle className="arc" cx="60" cy="60" r="52" style={{ stroke: color }} strokeDasharray={`${truth * length} ${length}`} transform="rotate(-90 60 60)" />}
      </svg>
      <b style={{ color }}>{pct(truth)}</b>
    </div>
  );
}

// Political lean as a half circle: -1 is the left end, 0 the top, +1 the right end.
// "marks" goes inside the drawing, "children" on top of it.
export function HalfCircle({ marks, children }) {
  const id = useId(); // two of these can be on one page, and their gradients need different names
  return (
    <>
      <div className="meter">
        <svg viewBox="0 0 132 74" aria-hidden="true">
          <defs><linearGradient id={id}><stop offset="0" /><stop offset=".5" /><stop offset="1" /></linearGradient></defs>
          <path d="M10 66A56 56 0 0 1 122 66" stroke={`url(#${id})`} />
          {marks}
        </svg>
        {children}
      </div>
      <div className="scale"><span>Left</span><span>Right</span></div>
    </>
  );
}

// "marks" is drawn under the pointer.
export const LeanMeter = ({ meter, marks }) => (
  <HalfCircle marks={<>{marks}<line x1="1" y1="66" x2="19" y2="66" transform={`rotate(${(meter.score + 1) * 90} 66 66)`} /></>}>
    <p><b>{meter.label}</b><span className="muted">{meter.score >= 0 ? "+" : ""}{meter.score.toFixed(2)}</span></p>
  </HalfCircle>
);

const GAPS = {
  louder: "Stronger words than the articles use",
  one_sided: "The articles give this as one side's view",
  unbacked: "None of the articles says this",
  against: "The articles say otherwise",
};

// Which words of the text give it its lean, each next to the article sentence it was compared with. "row" is the class each page uses.
export const WhyLean = ({ meter, row }) => (
  <>
    {(meter.slants ?? []).map((s, i) => (
      <div className={row} key={i}>
        <p><b>Leans {s.side}</b> “{s.words}”</p>
        <p className="muted">{GAPS[s.gap]}{s.sentence ? `: “${s.sentence}” (${s.outlet})` : "."}</p>
      </div>
    ))}
    {meter.phrases?.length > 0 && <p>Loaded phrases: {meter.phrases.join(", ")}</p>} {/* checks saved before December 25, 2026 */}
    <p className="muted">{meter.note}</p>
  </>
);

export const NO_ARTICLES = "No article about this story was found. It may be very new, or not covered by the outlets we can search. If it is old, choose Old news and add the year.";

export const FactChecks = ({ items }) => items.length > 0 && (
  <section>
    <h2>Professional fact-checks</h2>
    <ul>{items.map((f) => <li key={f.url}><Link url={f.url}>{f.publisher}</Link>: {f.rating}</li>)}</ul>
  </section>
);

// The article's own sentence behind "Supports" or "Disputes", so that the reader can judge it too.
export const Proof = ({ source: s }) => s.verdict !== "neutral" && <p className="proof">“{s.passage}”</p>;

export const reportTitle = (summary) => (summary.timeline ? "How the story developed" : "What the sources report");

export const Reported = ({ facts }) => (
  <ul>{facts.map((f, i) => <li key={i}>{f.text} <span className="muted">({f.outlet}, {f.date})</span></li>)}</ul>
);

// What an article softened, exaggerated or left out. "row" is the class each page uses for its rows.
export function FramingRows({ framing, row }) {
  const flagged = framing.items.filter((i) => i.label === "softened" || i.label === "exaggerated");
  const missing = framing.key_facts.filter((k) => k.status !== "included");
  return (
    <>
      <p className="muted">{framing.note}</p>
      {flagged.map((i, n) => (
        <div className={row} key={`flagged${n}`}>
          <p><b>{i.label}</b> “{i.article_quote}”</p>
          <p className="muted">{i.agree} of {i.mentions} sources agree</p>
        </div>
      ))}
      {missing.map((k, n) => (
        <div className={row} key={`missing${n}`}>
          <p><b>{k.status}</b> {k.text}</p>
          <p className="muted">Reported by {k.outlets.join(", ")}</p>
        </div>
      ))}
    </>
  );
}
