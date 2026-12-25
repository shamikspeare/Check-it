// The result of a check, in the side panel and in the dashboard. From top to bottom: score and article, political score, summary,
// facts checked, sources.

import { useRef } from "react";
import "./report.css";
import { FactChecks, LeanMeter, Link, NO_ARTICLES, outletsThat, pct, Proof, RAW, reportTitle, Ring, STANCE, truthColor, verdict, VERDICTS } from "../scores.jsx";
import Dropdown from "./Dropdown.jsx";
import Publisher from "./Publisher.jsx";

const LONG = 220; // characters: a longer typed text is cut, with all of it in the dropdown
const many = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// ---------- 1. what was checked ----------

function Checked({ result: r, detailed }) {
  const cut = !r.article && !r.raw_text && r.claim?.length > LONG;
  const full = r.raw_text || (cut && r.claim);
  return (
    <div className="checked">
      <p className={cut ? "title cut" : "title"}>{r.article ? <Link url={r.article.url}>{r.article.title || r.article.url}</Link> : r.claim}</p>
      {r.article && (
        <div className="by">
          <Publisher name={r.article.outlet} url={r.article.url} />
          {detailed && <time dateTime={r.article.published || undefined}>{shortDate(r.article.published)}</time>}
        </div>
      )}
      {full && <Dropdown label={RAW[r.input_type] ?? "Full text"}>{full}</Dropdown>}
    </div>
  );
}

// ---------- 2. political score ----------

// Where one label ends and the next begins. The same numbers as ZONES in backend/app/features/checks/service.py.
const CUTOFFS = [-0.75, -0.5, -0.2, 0.2, 0.5, 0.75];
const TICKS = CUTOFFS.map((x) => <line key={x} className="tick" x1="1" y1="66" x2="19" y2="66" transform={`rotate(${(x + 1) * 90} 66 66)`} />);

// One line on where the score comes from: how many phrases go further than the articles do, and to which side.
function whyScore({ label, slants, phrases }) {
  if (!slants) return phrases?.length ? `Based on ${many(phrases.length, "loaded phrase")} in the text.` : "Based on the wording of the text."; // checks saved before December 25, 2026
  if (!slants.length) return "Nothing in the text goes further than the articles do.";
  const count = (side) => slants.filter((s) => s.side === side).length;
  const [less, more] = [["left", count("left")], ["right", count("right")]].sort((a, b) => a[1] - b[1]);
  const lean = ([side, n]) => `${many(n, "phrase")} ${n === 1 ? "leans" : "lean"} ${side}`;
  if (less[1] === more[1]) return `As many phrases lean left as right (${more[1]} each).`;
  if (less[1]) return `${lean(more)}, ${less[1]} ${less[0]}, compared with the articles.`;
  return label === "Center" ? `Only ${lean(more)}, too little to move the score.` : `${lean(more)} compared with the articles.`;
}

// ---------- 3. summary ----------

// The first points, at most 3 and not much longer than a paragraph.
function firstPoints(facts) {
  const points = [];
  for (const { text } of facts) {
    if (points.length === 3 || (points.length && points.join(" ").length + text.length > 420)) break;
    points.push(text);
  }
  return points;
}

function stances(sources) {
  const count = (stance) => sources.filter((s) => s.verdict === stance).length;
  const say = (n, verb) => `${n} ${verb}${n === 1 ? "s" : ""}`;
  return `Of ${many(sources.length, "article")} found, ${say(count("support"), "support")} this and ${say(count("refute"), "dispute")} it.`;
}

// ---------- 4. facts checked ----------

const SHADES = { true: "good", mixed: "partly", false: "bad", unproven: "unknown" };

function Fact({ fact, detailed }) {
  const truth = fact.truth ?? null;
  const votes = { votes: fact.votes ?? [] };
  return (
    <li className={`fact ${SHADES[verdict(truth)]}`}>
      <p className="status">{truth === null ? "Not proven" : `${VERDICTS[verdict(truth)]}${detailed ? `, ${pct(truth)}` : ""}`}</p>
      <p>{fact.text}</p>
      <p className="votes">
        {truth === null ? "No source confirms or denies this." : `${outletsThat("support", votes)} support, ${outletsThat("refute", votes)} dispute.`} {pct(fact.confidence ?? null)} confidence
      </p>
    </li>
  );
}

// Checks saved before facts were judged one by one have a single score, for the whole claim.
const factsOf = (r) => r.claims ?? [{ text: r.fact || r.claim, truth: r.truth, confidence: r.confidence, votes: r.sources }];

// ---------- 5. sources ----------

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// "2026-12-23" -> "23 Dec". Read as text, because a Date would move it to another day in some time zones.
function shortDate(iso) {
  const [, year, month, day] = /^(\d{4})-(\d\d)-(\d\d)/.exec(iso ?? "") ?? [];
  if (!MONTHS[month - 1]) return "Date unknown";
  return `${Number(day)} ${MONTHS[month - 1]}${Number(year) === new Date().getFullYear() ? "" : ` ${year}`}`;
}

// The article a point was copied from. Points only carry the publisher and the date, so when several fit it stays open (undefined).
function articleOf(point, sources) {
  const same = sources.filter((s) => s.outlet === point.outlet && (s.published ?? "") === (point.date ?? ""));
  return same.length > 1 ? same.find((s) => s.passage?.includes(point.text)) : same[0];
}

// One entry per article with its points, in the order of the points, then the articles without one.
function entries(facts, sources) {
  const list = new Map();
  for (const point of facts) {
    const source = articleOf(point, sources);
    const key = source ?? point;
    if (!list.has(key)) list.set(key, { outlet: point.outlet, published: point.date, ...source, points: [] });
    list.get(key).points.push(point.text);
  }
  for (const s of sources) if (!list.has(s)) list.set(s, { ...s, points: [] });
  return [...list.values()];
}

const Source = ({ source: s, detailed }) => (
  <li className="source">
    <div>
      <Publisher name={s.outlet} url={s.url} />
      {STANCE[s.verdict] && <span className={`tag ${s.verdict}`}>{STANCE[s.verdict]}</span>}
    </div>
    {s.title && <p className="headline"><Link url={s.url}>{s.title}</Link></p>}
    {s.points.map((text) => <p key={text}>{text}</p>)}
    {s.passage && !s.points.includes(s.passage) && <Proof source={s} />}
    {detailed && s.headline_only && <p className="muted">Judged on the headline only: the site blocked the full article.</p>}
    <time dateTime={s.published || undefined}>{shortDate(s.published)}</time>
  </li>
);

// ---------- the whole report ----------

// The dashboard also passes what only it shows:
// scores: the newest scores, after a recheck. sources: the ones from rechecks too. detailed: percentages and dates that don't fit the panel.
// head, updates, whyLean and framing: its own parts, in their places.
export default function Report({ result: r, scores = r, sources = r.sources ?? [], detailed = false, head, updates, whyLean, framing }) {
  const list = useRef(null);
  const truth = scores.truth ?? null;
  const points = r.summary?.facts ?? [];

  function showSources() {
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.current.focus({ preventScroll: true });
    list.current.scrollIntoView({ behavior: calm ? "auto" : "smooth" });
  }

  return (
    <div className="result">
      <section className="top">
        {head}
        <div className="score">
          <Ring truth={truth} />
          <div>
            <strong style={{ color: truthColor(truth) }}>{sources.length ? VERDICTS[verdict(truth)] : "No coverage found"}</strong>
            <p className="muted">{pct(scores.confidence ?? null)} confidence</p>
          </div>
        </div>
        <Checked result={r} detailed={detailed} />
      </section>

      {updates}

      {r.meter && (
        <section className="lean">
          <h2>Political score</h2>
          <LeanMeter meter={r.meter} marks={TICKS} />
          <p className="muted">{whyScore(r.meter)}</p>
          {whyLean}
        </section>
      )}

      {(points.length > 0 || sources.length > 0) && (
        <section className="brief">
          <h2>{reportTitle(r.summary ?? {})}</h2>
          {points.length ? firstPoints(points).map((text) => <p key={text}>{text}</p>) : <p>{stances(sources)}</p>}
          <button onClick={showSources}>
            Check all sources
            <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3v10M4 9l4 4 4-4" /></svg>
          </button>
        </section>
      )}

      <section className="facts">
        <h2>Facts checked</h2>
        <ul>{factsOf({ ...r, ...scores }).map((fact, i) => <Fact key={i} fact={fact} detailed={detailed} />)}</ul>
        {r.opinion && <p className="muted">Opinion, not checked: {r.opinion}</p>}
      </section>

      {framing}

      <section className="sources" ref={list} tabIndex={-1} aria-label="Sources">
        <h2>Sources</h2>
        <ul>{entries(points, sources).map((s, i) => <Source key={i} source={s} detailed={detailed} />)}</ul>
        {!sources.length && <p className="muted">{NO_ARTICLES}</p>}
        <FactChecks items={r.factchecks ?? []} />
      </section>
    </div>
  );
}
