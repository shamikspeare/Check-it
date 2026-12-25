// The dashboard: one user's overview, history and full results, all read from this browser. The open check is kept in the address (#<check id>).

import { useEffect, useRef, useState } from "react";
import logo from "../../brand/logo.svg";
import { cancelCheck } from "../backend.js";
import { CHECK, loadChecks, saveRecheck } from "../history.js";
import { getInstallId } from "../install.js";
import Check from "./Check.jsx";
import History from "./History.jsx";
import Overview from "./Overview.jsx";
import { requestRecheck } from "./recheck.js";

const hashId = () => location.hash.slice(1);
const open = (id) => { location.hash = id; };

function useOpenId() {
  const [id, setId] = useState(hashId);
  useEffect(() => {
    const update = () => setId(hashId());
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return id;
}

// The whole history, newest first. A check that finishes while the dashboard is open appears by itself.
function useChecks() {
  const [checks, setChecks] = useState(null); // null until Chrome has answered
  useEffect(() => {
    const load = async () => setChecks(await loadChecks());
    const onChange = (changes) => { if (Object.keys(changes).some((k) => k.startsWith(CHECK))) load(); };
    chrome.storage.local.onChanged.addListener(onChange);
    load();
    return () => chrome.storage.local.onChanged.removeListener(onChange);
  }, []);
  return checks;
}

export default function Dashboard() {
  const checks = useChecks();
  const openId = useOpenId();
  const [filter, setFilter] = useState(""); // one of VERDICTS, or "" for all
  const [search, setSearch] = useState("");
  const [rechecking, setRechecking] = useState(null); // { id, progress } of the check being rechecked
  const running = useRef(null); // what cancels it
  const [recheckError, setRecheckError] = useState({ id: "", message: "" });
  const detail = useRef(null);

  const check = checks?.find((c) => c.id === openId);

  useEffect(() => {
    if (check) detail.current.focus({ preventScroll: true });
  }, [check?.id]);

  if (!checks) return null;

  async function recheck(c) {
    const id = crypto.randomUUID(), stop = new AbortController();
    const onProgress = (progress) => { if (!stop.signal.aborted) setRechecking({ id: c.id, progress }); };
    running.current = { id, stop };
    setRechecking({ id: c.id, progress: {} });
    setRecheckError({ id: "", message: "" });
    try {
      await saveRecheck(c.id, await requestRecheck(c, { id, signal: stop.signal, onProgress }));
    } catch (e) {
      if (!stop.signal.aborted) setRecheckError({ id: c.id, message: e.message });
    }
    setRechecking(null);
  }

  async function cancelRecheck() {
    running.current.stop.abort();
    cancelCheck(running.current.id, await getInstallId());
  }

  const back = <button className="pill back" onClick={() => open("")}>Back to history</button>;

  // narrow windows show the list or the check, not both
  return (
    <div className={openId || !checks.length ? "open" : ""}>
      <header className="bar"><h1><img className="logo" src={logo} alt="check-it" /></h1></header>

      {checks.length > 0 && <Overview checks={checks} filter={filter} setFilter={setFilter} open={open} />}

      <div className="desk">
        <History key={filter} checks={checks} filter={filter} clearFilter={() => setFilter("")} openId={openId} open={open} search={search} setSearch={setSearch} />
        <main className="detail" tabIndex="-1" ref={detail}>
          {check ? (
            <>
              {back}
              <Check key={check.id} check={check} progress={rechecking?.id === check.id ? rechecking.progress : null} blocked={Boolean(rechecking)}
                error={recheckError.id === check.id ? recheckError.message : ""} onRecheck={() => recheck(check)} onCancel={cancelRecheck} />
            </>
          ) : openId ? (
            <>{back}<p className="error">This check isn't in your history.</p></>
          ) : checks.length ? (
            <><h2 className="big">Pick a check</h2><p className="muted">Choose one from your history to see its scores, sources and transcript.</p></>
          ) : (
            <><h2 className="big">No checks yet</h2><p>Click the Check it icon in the toolbar and check a video, a snip, an article or some text. The result is saved here, on this computer.</p></>
          )}
        </main>
      </div>
    </div>
  );
}
