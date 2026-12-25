const MIN_TEXT = 10; // characters, same as the backend
const LINK = /^(https?:\/\/)?[\w-]+(\.[\w-]+)*\.[a-z]{2,}(:\d+)?([/?#]\S*)?$/i; // one address and nothing else

const NEWS = [["latest", "Latest news"], ["old", "Old news"]]; // old: the first reports, then the latest ones

const Arrow = () => <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 8h11M9 3.5L13.5 8 9 12.5" /></svg>;

const Go = ({ label, ready }) => (
  <button className="go" aria-label={label} title={label} disabled={!ready}>
    <Arrow />
  </button>
);

export default function Home({ notice, ask, onListen, explainListen, link, setLink, text, setText, news, setNews, onArticle, onEverywhere }) {
  const address = link.trim();
  const claim = text.trim();
  const linkReady = LINK.test(address);
  const claimReady = claim.length >= MIN_TEXT;

  function checkLink(e) {
    e.preventDefault();
    if (linkReady) ask({ type: "check", kind: "link", value: /^https?:/i.test(address) ? address : `https://${address}` });
  }

  function checkText(e) {
    e.preventDefault();
    if (claimReady) ask({ type: "check", kind: "text", value: { claim, news } });
  }

  function onKeyDown(e) { // Enter checks, Shift+Enter starts a new line
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    e.currentTarget.form.requestSubmit();
  }

  return (
    <main className="home">
      {notice && (
        <p className="notice" role="alert">
          <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5" /><path d="M8 7.5V11M8 5v.01" /></svg>
          {notice}
        </p>
      )}

      {onArticle && <button className="pill detected" onClick={onArticle}><i aria-hidden="true" />Article detected. Show it</button>}

      <div className="tap">
        <button className="play" onClick={onListen}>
          <span className="shape">
            <svg viewBox="8 8 104 104" aria-hidden="true">
              <circle className="dots" cx="60" cy="60" r="48" pathLength="96" />
              <g className="glyph">
                <path d="M49 41v38l31-19z" />
              </g>
            </svg>
          </span>
          Listen to a video
          <span className="arrow" aria-hidden="true"><Arrow /></span>
        </button>
        {explainListen && <p className="why">Chrome asks once to “read all websites”. Check it only uses this to hear the tab. The panel then closes: click the Check it icon to go on.</p>}
        <button className="snap" onClick={() => ask({ type: "snip" })}>
          <span className="shape">
            <svg viewBox="8 8 104 104" aria-hidden="true">
              <rect className="dots" x="13" y="13" width="94" height="94" rx="14" pathLength="96" />
              <g className="glyph">
                <path d="M39 48h9l5-8h14l5 8h9a5 5 0 0 1 5 5v24a5 5 0 0 1-5 5H39a5 5 0 0 1-5-5V53a5 5 0 0 1 5-5z" />
                <circle className="lens" cx="60" cy="64" r="9.5" />
              </g>
            </svg>
          </span>
          Snip a post
          <span className="arrow" aria-hidden="true"><Arrow /></span>
        </button>
      </div>

      <form className="field blue" onSubmit={checkLink} noValidate>
        <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 2h11v12h-11zM5 5h6M5 8h6M5 11h3" /></svg>
        <input type="url" placeholder="Paste an article link" aria-label="Article link" autoComplete="off" value={link} onChange={(e) => setLink(e.target.value)} />
        <Go label="Check article" ready={linkReady} />
      </form>

      <form className="field box green" onSubmit={checkText}>
        <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 5V2.5h11V5M8 2.5v11M6 13.5h4" /></svg>
        <textarea rows="4" maxLength="3000" placeholder="Type a headline or claim" aria-label="Headline or claim" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown} />
        <div className="age">
          {NEWS.map(([value, name]) => (
            <label key={value}><input type="radio" name="news" value={value} checked={news === value} onChange={() => setNews(value)} />{name}</label>
          ))}
        </div>
        <Go label="Check claim" ready={claimReady} />
      </form>
      {/* The count of checks left today goes here. */}
      <footer className="uses">
        {onEverywhere && <button className="everywhere" onClick={onEverywhere}>Detect articles on all sites</button>}
      </footer>
    </main>
  );
}
