import logo from "../brand/logo-dark.svg"; // white letters, for the dark top
import Hero from "./Hero.jsx";
import { OpenPanel, PickWhat, ReadResult } from "./StepPictures.jsx";
import panel from "./panel.webp";

const WAYS = [
  { title: "Videos", text: "Listens to the tab you're watching.", icon: <path fill="currentColor" stroke="none" d="M5 2l16 10L5 22z" /> },
  { title: "Posts", text: "Snip any part of a web page.", icon: <path d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5" /> },
  { title: "Articles", text: "Paste the link.", icon: <path d="M4 3h16v18H4zM8 8h8M8 12h8M8 16h4" /> },
  { title: "Claims", text: "Type a headline or a sentence.", icon: <path d="M4 7V4h16v3M12 4v16M8.5 20h7" /> },
];

const STEPS = [
  { Picture: OpenPanel, title: "Open the side panel", text: "Click the Check it icon in Chrome." },
  { Picture: PickWhat, title: "Choose what to check", text: "We compare it with recent news coverage." },
  { Picture: ReadResult, title: "Read the result", text: "Open any source and judge for yourself." },
];

const SCORES = [
  { title: "Truth", text: "Each fact is compared with articles that support or dispute it." },
  { title: "Confidence", text: "Higher when more outlets report it and agree." },
  { title: "Political lean", text: "Shown for political claims only." },
  { title: "Sources", text: "Every article, with its outlet and date." },
];

const PRIVACY = [
  "No account, name or email. We store a random ID and a daily count of your checks.",
  "Your history stays in Chrome, on your computer.",
  "What you check goes to our server, Groq and news search services. We don't save it.",
];

const LIMITS = ["English only, for now.", "Best with news from the past month.", "It can be wrong, so open the sources."];

const LINKS = [["#ways", "What you can check"], ["#how", "How it works"], ["#privacy", "Privacy"]];

// Phones: the page's links behind one button. The browser opens and closes a popover itself, also on Esc or a tap outside it,
// and tells screen readers whether it is open.
const Menu = () => (
  <>
    <button className="burger" type="button" popoverTarget="menu" aria-label="Menu">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><path d="M4 7h16" /><path d="M4 12h16" /><path d="M4 17h16" /></svg>
    </button>
    <nav className="menu" id="menu" popover="auto" aria-label="Page">
      {LINKS.map(([href, name]) => <a key={href} href={href} onClick={(e) => e.currentTarget.parentElement.hidePopover()}>{name}</a>)}
    </nav>
  </>
);

export default function Home() {
  return (
    <>
      <div className="top">
        <header>
          <Menu />
          <a className="logo" href="#top"><img src={logo} width="178" height="36" alt="check-it" /></a>
          <nav className="links" aria-label="Page">
            {LINKS.map(([href, name]) => <a key={href} href={href}>{name}</a>)}
          </nav>
        </header>
        <Hero />
      </div>

      <main>
        <section className="ways" id="ways">
          <h2>What you can check</h2>
          <ul>
            {WAYS.map(({ title, text, icon }) => (
              <li key={title}>
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">{icon}</svg>
                <h3>{title}</h3>
                <p>{text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="how" id="how">
          <h2>How it works</h2>
          <ol>
            {STEPS.map(({ Picture, title, text }, i) => (
              <li key={title}>
                <Picture />
                <span>{i + 1}</span>
                <div><h3>{title}</h3><p>{text}</p></div>
              </li>
            ))}
          </ol>
        </section>

        <section className="result" id="result">
          <div>
            <h2>Every score shows its sources</h2>
            <ul>{SCORES.map(({ title, text }) => <li key={title}><h3>{title}</h3><p>{text}</p></li>)}</ul>
          </div>
          <figure>
            <img src={panel} width="360" height="726" alt="Example result in the side panel: a claim about library closures scores 12%, likely false, with 84% confidence and a slight left lean." />
            <figcaption>Example, not a real story</figcaption>
          </figure>
        </section>

        <section className="trust">
          <div id="privacy">
            <h2>Private by default</h2>
            <ul>{PRIVACY.map((text) => <li key={text}>{text}</li>)}</ul>
          </div>
          <div>
            <h2>Know its limits</h2>
            <ul>{LIMITS.map((text) => <li key={text}>{text}</li>)}</ul>
          </div>
        </section>

        <section className="end">
          <h2>You decide</h2>
          <a className="btn pink" href="#top">Get the extension</a>
        </section>
      </main>

      <footer><span>Automated scores, not professional fact-checks.</span><span>Check it</span></footer>
    </>
  );
}
