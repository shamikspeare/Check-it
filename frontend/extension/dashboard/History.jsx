import { Fragment, useState } from "react";
import { pct, VERDICTS } from "../scores.jsx";
import { day, KINDS, latest, time, titleOf, verdictOf } from "./checks.js";

const PAGE = 30; // checks listed at a time

const Item = ({ check: c, isOpen, open }) => (
  <button className="item" aria-current={isOpen} onClick={() => open(c.id)}>
    <b className={verdictOf(c)}>{pct(latest(c).truth)}</b>
    <span>
      <span className="claim">{titleOf(c)}</span>
      <span className="muted">{KINDS[c.input_type]}, {time(c.created_at)}{c.meter && `, ${c.meter.label.toLowerCase()}`}</span>
    </span>
  </button>
);

export default function History({ checks, filter, clearFilter, openId, open, search, setSearch }) {
  const [shown, setShown] = useState(PAGE);

  const wanted = search.trim().toLowerCase();
  const found = checks.filter((c) => (!filter || verdictOf(c) === filter)
    && (!wanted || c.claim.toLowerCase().includes(wanted) || titleOf(c).toLowerCase().includes(wanted)));
  const listed = found.slice(0, shown);

  return (
    <section className="list" aria-label="History">
      <input type="search" placeholder="Search your checks" aria-label="Search your checks" maxLength="200"
        value={search} onChange={(e) => { setSearch(e.target.value); setShown(PAGE); }} />
      {filter && <p className="filter"><span>Showing: {VERDICTS[filter]}</span><button className="pill" onClick={clearFilter}>Show all</button></p>}
      <div className="checks">
        {listed.map((c, i) => (
          <Fragment key={c.id}>
            {day(c.created_at) !== (i && day(listed[i - 1].created_at)) && <h2>{day(c.created_at)}</h2>}
            <Item check={c} isOpen={c.id === openId} open={open} />
          </Fragment>
        ))}
        {!found.length && <p className="muted">{checks.length ? "No checks match." : "Your checks will be listed here."}</p>}
      </div>
      {found.length > shown && <button className="pill more" onClick={() => setShown(shown + PAGE)}>Show older checks</button>}
    </section>
  );
}
