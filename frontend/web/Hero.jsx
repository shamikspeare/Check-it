import { useEffect, useState } from "react";
import phone from "./phone.webp";
import Shield3D from "./shield3d/Shield3D.jsx";

// Paste the Chrome Web Store address here once the extension is published.
const STORE_URL = "";

// The extension marks this page while it is installed: data-check-it="installed" on <html> (extension/homepage.js).
const page = document.documentElement;
const isInstalled = () => page.dataset.checkIt === "installed";

function useInstalled() {
  const [installed, setInstalled] = useState(isInstalled);
  useEffect(() => {
    const update = () => setInstalled(isInstalled());
    const watcher = new MutationObserver(update);
    watcher.observe(page, { attributeFilter: ["data-check-it"] });
    update(); // it may have been marked between the first render and now
    return () => watcher.disconnect();
  }, []);
  return installed;
}

const Icon = ({ d }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" aria-hidden="true"><path d={d} /></svg>
);

export default function Hero() {
  const installed = useInstalled();
  const [hint, setHint] = useState("");

  function install(e) {
    if (STORE_URL) return;
    e.preventDefault();
    setHint("Coming soon to the Chrome Web Store.");
  }

  function openDashboard() {
    if (installed) document.dispatchEvent(new CustomEvent("check-it:open-dashboard")); // the extension opens it
    else setHint("Install the extension first.");
  }

  const dashboard = (
    <button className={installed ? "btn solid" : "btn off"} aria-disabled={!installed} onClick={openDashboard}>
      {!installed && <Icon d="M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4" />}Go to dashboard
    </button>
  );

  return (
    <section className="hero" id="top">
      <div>
        <h1>Check it<br />before you<br /><span>believe it</span></h1>
        <p>Fact-checks what you watch and read.</p>
        <p className="free">No account needed.</p>
        <div className="actions">
          {installed ? (
            <>
              {dashboard}
              <span className="btn done"><Icon d="M4 12l6 6L20 6" />Extension installed</span>
            </>
          ) : (
            <>
              <a className="btn pink" href={STORE_URL || "#top"} onClick={install}><Icon d="M12 3v12M6 10l6 6 6-6M4 21h16" />Install extension</a>
              {dashboard}
            </>
          )}
        </div>
        <p className="hint" aria-live="polite">{installed ? "" : hint}</p>
      </div>
      <div className="art">
        <img src={phone} width="1192" height="1154" alt="A shocking news article bursts out of a phone, and a pink shield with a tick stops it." />
        <Shield3D className="shield" />
      </div>
    </section>
  );
}
