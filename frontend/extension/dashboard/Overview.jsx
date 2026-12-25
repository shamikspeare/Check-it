import { HalfCircle, VERDICTS } from "../scores.jsx";
import { allSources, verdictOf } from "./checks.js";

const countOf = (n) => `${n} ${n === 1 ? "check" : "checks"}`;

function getStats(checks) {
  const verdicts = { true: 0, mixed: 0, false: 0, unproven: 0 };
  const cited = new Map(); // outlet -> how many checks cite it; two articles in one check count once
  for (const c of checks) {
    verdicts[verdictOf(c)] += 1;
    for (const outlet of new Set(allSources(c).map((s) => s.outlet))) cited.set(outlet, (cited.get(outlet) ?? 0) + 1);
  }
  return { verdicts, political: checks.filter((c) => c.meter), outlets: [...cited].sort((a, b) => b[1] - a[1]).slice(0, 5) };
}

function LeanDot({ check, open }) { // one political check on the half circle
  const angle = ((check.meter.score + 1) / 2) * Math.PI;
  const text = `${check.meter.label}: ${check.claim.slice(0, 120)}`;
  const place = { left: `${((66 - 56 * Math.cos(angle)) / 132) * 100}%`, top: `${((66 - 56 * Math.sin(angle)) / 74) * 100}%` };
  return <button style={place} title={text} aria-label={text} onClick={() => open(check.id)} />;
}

export default function Overview({ checks, filter, setFilter, open }) {
  const { verdicts, political, outlets } = getStats(checks);
  const keys = Object.keys(VERDICTS);
  return (
    <section className="overview" aria-label="Overview">
      <div>
        <h2 className="big">{countOf(checks.length)}</h2>
        <div className="split" aria-hidden="true">{keys.filter((k) => verdicts[k]).map((k) => <i key={k} className={k} style={{ flex: verdicts[k] }} />)}</div>
        <div className="counts">
          {keys.map((k) => (
            <button key={k} className={k} aria-pressed={k === filter} disabled={!verdicts[k]} onClick={() => setFilter(k === filter ? "" : k)}>
              <b>{verdicts[k]}</b> {VERDICTS[k]}
            </button>
          ))}
        </div>
      </div>
      <div>
        <h2>Where political claims lean</h2>
        {political.length ? (
          <HalfCircle>
            {political.map((c) => <LeanDot key={c.id} check={c} open={open} />)}
            <p><b>{political.length}</b><span className="muted">political</span></p>
          </HalfCircle>
        ) : <p className="muted">None of your checks were political.</p>}
      </div>
      <div>
        <h2>Outlets cited most</h2>
        {outlets.length ? (
          <ol className="outlets">{outlets.map(([outlet, n]) => <li key={outlet}><span>{outlet}</span><span className="muted">{countOf(n)}</span></li>)}</ol>
        ) : <p className="muted">No news sources found yet.</p>}
      </div>
    </section>
  );
}
