// The side panel. Home has the four ways to check: listen, snip, article link and text. When a news article is open, one button
// takes their place. The other screens show what happens next.
// background.js runs the checks and keeps the state in chrome.storage.session; this page only shows it and sends requests.

import { useEffect, useRef, useState } from "react";
import logo from "../../brand/logo.svg";
import logoDark from "../../brand/logo-dark.svg"; // white letters, for incognito
import { useAllSites, useArticle } from "./article.js";
import Found from "./Found.jsx";
import Home from "./Home.jsx";
import { usePermission } from "./permission.js";
import Result from "./Result.jsx";
import { Checking, Failed, Listening, Snipping } from "./Stages.jsx";

const cancel = () => chrome.runtime.sendMessage({ to: "background", type: "cancel" });
const goHome = () => chrome.storage.session.set({ state: { phase: "idle" } });

async function ask(msg) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  chrome.runtime.sendMessage({ to: "background", tab, ...msg });
}

// Follows one value in chrome.storage.session. It is undefined until Chrome has answered.
function useSession(key, empty) {
  const [value, setValue] = useState();
  useEffect(() => {
    const onChange = (changes) => { if (changes[key]) setValue(changes[key].newValue ?? empty); };
    chrome.storage.session.onChanged.addListener(onChange);
    chrome.storage.session.get(key).then((saved) => setValue(saved[key] ?? empty));
    return () => chrome.storage.session.onChanged.removeListener(onChange);
  }, []);
  return [value, setValue];
}

const TAB_SOUND = { permissions: ["tabCapture"] }; // optional in manifest.json, because Chrome describes it as reading all your data on all websites
const NO_SOUND = "Check it can't hear the video without this permission. Press Listen to a video to try again.";

const IDLE = { phase: "idle" };
const TITLES = { recording: "Listening", snipping: "Snip", checking: "Checking", error: "Couldn't check this", done: "Result" };

export default function SidePanel() {
  const [state] = useSession("state", IDLE);
  const [incognito, showIncognito] = useSession("incognito", false);
  const [link, setLink] = useState(""); // kept here so that they are still there after an error
  const [text, setText] = useState("");
  const [news, setNews] = useState("latest"); // or "old": what the typed text is

  const [clicked] = useSession("clicked", 0);
  const idle = state?.phase === "idle";
  const [allSites, askAllSites] = useAllSites();
  const [canListen, askTabSound] = usePermission(TAB_SOUND);
  const article = useArticle(clicked, idle, allSites);
  const shownArticle = useRef(null); // stays while its screen fades out
  if (article) shownArticle.current = article;
  const [manualFor, setManualFor] = useState(""); // the article for which the user wants the normal controls
  const [seen, setSeen] = useState(null);
  if (article !== seen) { // a new article must not take the screen away from somebody who is typing
    setSeen(article);
    if (article && article.page !== seen?.page && (link || text)) setManualFor(article.page);
  }
  const found = Boolean(idle && article && !state.notice && manualFor !== article.page);

  // The page removes the snip box and answers. If it can't, the page was closed or reloaded and the box is already gone.
  const cancelSnip = () => chrome.tabs.sendMessage(state.tabId, { type: "cancelSnip" }).catch(goHome);

  // A notice is about the page it appeared on, so it makes room for the next article. The start screen without it is the same state.
  useEffect(() => { if (article && idle && state.notice) goHome(); }, [article?.page]);

  useEffect(() => {
    if (state?.phase === "done") { setLink(""); setText(""); setNews("latest"); }
    if (state?.phase !== "snipping") return;
    const onKey = (e) => { if (e.key === "Escape") cancelSnip(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [state]);

  async function listen() {
    if (!(await askTabSound())) return chrome.storage.session.set({ state: { phase: "idle", notice: NO_SOUND } });
    if (canListen !== false) return ask({ type: "play" });
    // Allowed just now. A click on the icon only covers what was allowed at that moment, and Chrome ignores a second click on the
    // same page. So the extension restarts, which closes this panel, and the next click covers the sound too.
    if (incognito) await chrome.storage.local.set({ keepIncognito: true }); // the restart clears storage.session
    chrome.runtime.reload();
  }

  // Incognito stays on until it is turned off or Chrome closes. Turning it on also covers the check that is running now.
  function setIncognito(on) {
    showIncognito(on);
    chrome.storage.session.set(on ? { incognito: true, private: true } : { incognito: false });
  }

  return (
    <>
      <nav>
        <img className="logo" src={incognito ? logoDark : logo} alt="check-it" />
        <label className="switch" title="Your results won't be added to your history. What you check is still sent to be checked.">
          Incognito
          <input type="checkbox" id="incognito" role="switch" checked={Boolean(incognito)} onChange={(e) => setIncognito(e.target.checked)} />
        </label>
      </nav>

      <div className="head">
        {found ? <h1 className="ask">Auto article<br />detected</h1> : idle ? <h1 className="ask">Is it true?<br /><span>Check it.</span></h1> : <h1>{TITLES[state?.phase]}</h1>}
        <a className="pill" href="dashboard.html" target="_blank">
          <svg className="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 2h5v7H2zM9 2h5v4H9zM9 8.5h5V14H9zM2 11.5h5V14H2z" /></svg>
          Open dashboard
        </a>
      </div>

      <p className="spoken" role="status">{found && `Article detected: ${article.title}`}</p>
      {idle && (
        <div className={found ? "start on" : "start"}>
          <div className="wash blue" />
          <div className="controls" inert={found}>
            <Home notice={state.notice} ask={ask} onListen={listen} explainListen={canListen === false} link={link} setLink={setLink} text={text} setText={setText} news={news} setNews={setNews}
              onArticle={article && !found && !state.notice ? () => setManualFor("") : null}
              onEverywhere={allSites === false ? askAllSites : null} />
          </div>
          <div className="auto" inert={!found}>
            {shownArticle.current && (
              <Found article={shownArticle.current} onManual={() => setManualFor(article.page)}
                onCheck={() => ask({ type: "check", kind: "link", value: article.url })} />
            )}
          </div>
        </div>
      )}
      <main className="view" aria-live="polite" hidden={!state || state.phase === "idle"}>
        {state?.phase === "recording" && <Listening {...state} onStop={() => chrome.runtime.sendMessage({ to: "offscreen", type: "stop" })} onCancel={cancel} />}
        {state?.phase === "snipping" && <Snipping onCancel={cancelSnip} />}
        {state?.phase === "checking" && <Checking {...state} onCancel={cancel} />}
        {state?.phase === "error" && <Failed message={state.message} onRetry={goHome} />}
        {state?.phase === "done" && <Result result={state.result} onNew={goHome} />}
      </main>
    </>
  );
}
