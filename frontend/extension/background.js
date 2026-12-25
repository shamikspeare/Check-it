// Runs the checks the side panel asks for: play (record the tab), snip, link and text.
// The state lives in chrome.storage.session because Chrome shuts this worker down when it is idle.
// Sound and images only pass through as messages. They are never put in storage.

import { cancelCheck } from "./backend.js";
import { saveCheck } from "./history.js";
import { getInstallId } from "./install.js";
import { selectArea } from "./snip.js";

const CLICK_ICON = "Click the Check it icon in Chrome's toolbar to use this tab, then try again.";

chrome.runtime.onInstalled.addListener(async () => {
  const installId = await getInstallId();
  fetch("http://localhost:8000/users", { method: "POST", headers: { "X-Install-ID": installId } })
    .catch(() => console.warn("The backend is off, so this ID will be stored with the first check instead."));
});

// The side panel restarts the extension once, when the user first allows Listen. Incognito must still be on afterwards.
chrome.storage.local.get("keepIncognito").then(async ({ keepIncognito }) => {
  if (!keepIncognito) return;
  await chrome.storage.session.set({ incognito: true });
  await chrome.storage.local.remove("keepIncognito");
});

const setState = (state) => chrome.storage.session.set({ state });
const workerOpen = async () => (await chrome.runtime.getContexts({ contextTypes: ["OFFSCREEN_DOCUMENT"] })).length > 0;

// The icon only opens the panel. The click also makes Chrome allow Play and Snip on this tab, until it moves to another site.
chrome.action.onClicked.addListener(async (tab) => {
  chrome.sidePanel.open({ windowId: tab.windowId }); // first, before any await: Chrome only allows it right after the click
  chrome.storage.session.set({ clicked: Date.now() }); // an open panel can now read this page, and looks whether it is an article
  const { state } = await chrome.storage.session.get("state");
  const crashed = ["recording", "checking"].includes(state?.phase) && !(await workerOpen());
  if (state?.notice || crashed) await setState({ phase: "idle" });
});

// ---------- what the side panel and the snip box ask for ----------

const ACTIONS = {
  async play({ tab }) {
    if (!tab.url) return setState({ phase: "idle", notice: CLICK_ICON }); // Chrome hides the address until the icon is clicked
    await setPrivate(tab);
    const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
    await startWorker({ type: "record", streamId });
  },

  async snip({ tab }) {
    if (!tab.url) return setState({ phase: "idle", notice: CLICK_ICON });
    await setPrivate(tab);
    const image = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: selectArea, args: [image] });
    await setState({ phase: "snipping", tabId: tab.id });
  },

  snipped: ({ image }) => startWorker({ type: "check", kind: "screenshot", value: image }),
  snipCancelled: () => setState({ phase: "idle" }),

  async check({ tab, kind, value }) { // kind: link or text
    await setPrivate(tab);
    await startWorker({ type: "check", kind, value });
  },

  // Closing the hidden page ends the recording or the request, and the backend is told to stop too.
  async cancel() {
    const { state } = await chrome.storage.session.get("state");
    if (!["recording", "checking"].includes(state?.phase)) return; // it ended just before the click
    cancelled = state.id;
    if (await workerOpen()) await chrome.offscreen.closeDocument();
    await setState({ phase: "idle" });
    if (state.id) cancelCheck(state.id, await getInstallId()); // not awaited: a new check can start right away
  },

  openDashboard: () => chrome.tabs.create({ url: "dashboard.html" }), // from the button on the homepage
};

let cancelled; // ID of the last cancelled check: a result that was already on its way must not show up
let starting = false; // a fast double click must not start two checks

async function run(msg) {
  if (starting) return;
  starting = true;
  try {
    await ACTIONS[msg.type](msg);
  } catch (e) {
    // On the publishers' sites we see the address without a click on the icon, but recording and snipping still need that click.
    if (/activeTab/.test(e.message) && /^https?:/.test(msg.tab?.url)) return await setState({ phase: "idle", notice: CLICK_ICON });
    await setState({ phase: "error", message: `Can't use this tab: ${e.message}` });
  } finally {
    starting = false;
  }
}

// "private" is this check's own copy: turning the switch off while it runs doesn't save it after all
async function setPrivate(tab) {
  const { incognito } = await chrome.storage.session.get("incognito");
  await chrome.storage.session.set({ private: Boolean(incognito) || tab.incognito });
}

// The hidden page records and waits for the backend, because this worker is shut down before a slow check ends.
async function startWorker(msg) {
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["USER_MEDIA", "BLOBS"],
    justification: "Record the sound of the tab the user chose, and send what they want checked",
  });
  await chrome.runtime.sendMessage({ to: "offscreen", installId: await getInstallId(), ...msg });
}

// ---------- what the hidden page reports ----------

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.to !== "background") return;
  if (msg.state) save(msg.state);
  else run(msg);
});

async function save(state) {
  const late = () => state.id && state.id === cancelled;
  if (late()) return;
  const ended = state.phase === "done" || state.phase === "error";
  if (ended) await chrome.offscreen.closeDocument(); // before the panel offers a new check, which opens it again
  if (late()) return; // cancelled while the page was closing
  await setState(state);
  if (state.phase !== "done") return;
  const { private: isPrivate } = await chrome.storage.session.get("private");
  if (!isPrivate) await saveCheck(state.result); // text and scores only: the result never holds the sound or the image
}
