// One check in full.

import { Fragment } from "react";
import { foundNews } from "../history.js";
import Dropdown from "../report/Dropdown.jsx";
import Progress from "../report/Progress.jsx";
import Report from "../report/Report.jsx";
import { FramingRows, Link, pct, Reported, verdict, VERDICTS, WhyLean } from "../scores.jsx";
import { allSources, day, KINDS, latest, rechecksOf, time } from "./checks.js";

const when = (iso) => `${new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long" })}, ${time(iso)}`;

const Score = ({ truth }) => (
  <b className={verdict(truth)}>{truth === null ? VERDICTS.unproven : `${pct(truth)}, ${VERDICTS[verdict(truth)].toLowerCase()}`}</b>
);

function Recheck({ recheck: x }) {
  if (!foundNews(x)) return <div className="row"><p className="muted">{when(x.checked_at)}: no new coverage</p></div>;
  return (
    <div className="row">
      <p>{when(x.checked_at)}: <Score truth={x.truth} /></p>
      {x.updates.facts.length > 0 && <Reported facts={x.updates.facts} />}
      {!x.updates.facts.length && x.sources.length > 0 && <p>The new articles add nothing to what was already reported.</p>}
      {x.factchecks.map((f) => <p key={f.url}>New fact-check from <Link url={f.url}>{f.publisher}</Link>: {f.rating}</p>)}
      {x.sources.length > 0 && (
        <p className="muted">New sources: {x.sources.map((s, i) => <Fragment key={s.url}>{i > 0 && ", "}<Link url={s.url}>{s.outlet}</Link></Fragment>)}</p>
      )}
    </div>
  );
}

// progress: { text, done } while this check is being rechecked. blocked: any check is, and only one can be at a time.
function Updates({ check: c, progress, blocked, error, onRecheck, onCancel }) {
  const past = rechecksOf(c);
  return (
    <section className="updates">
      <button className="recheck" disabled={blocked} aria-busy={Boolean(progress)} onClick={onRecheck}>
        <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.6-5.9M20 2.5v5h-5" /></svg>
        {progress ? "Rechecking…" : "Recheck for updates"}
      </button>
      {progress && (
        <div className="running">
          <Progress {...progress} />
          <button className="pill" onClick={onCancel}>Cancel</button>
          <p className="muted">Keep this page open.</p>
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {past.toReversed().map((x) => <Recheck key={x.checked_at} recheck={x} />)}
      {past.length > 0 && <div className="row"><p>{when(c.created_at)}: <Score truth={c.truth} /> <span className="muted">(first check)</span></p></div>}
    </section>
  );
}

export default function Check({ check: c, ...recheck }) {
  return (
    <Report
      result={c} scores={latest(c)} sources={allSources(c)} detailed
      head={<p className="muted when">{KINDS[c.input_type]} checked on {day(c.created_at)} at {time(c.created_at)}</p>}
      updates={<Updates check={c} {...recheck} />}
      whyLean={c.meter && <Dropdown label="Why this score"><WhyLean meter={c.meter} row="row" /></Dropdown>}
      framing={c.framing && (
        <section className="framing">
          <h2>Framing: {c.framing.label.toLowerCase()}{c.framing.score !== null && `, ${pct(c.framing.score)}`}</h2>
          <FramingRows framing={c.framing} row="row" />
        </section>
      )}
    />
  );
}
