// Records the tab's sound and sends every kind of check to the backend. Runs in a hidden page: service workers can't record,
// and Chrome shuts them down before a slow check ends. Sound and images stay in memory and are gone when this page closes.

import { json, runCheck } from "./backend.js";

const MIN_SECONDS = 10; // shorter clips are too small to hold a checkable claim
const MAX_SECONDS = 90;
const SILENCE = 0.005; // loudest sample (0 to 1) below this = the video was muted or paused

let recorder = null;

const report = (state) => chrome.runtime.sendMessage({ to: "background", state });

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.to !== "offscreen") return;
  if (msg.type === "record") record(msg.streamId, msg.installId).catch((e) => report({ phase: "error", message: `Can't record this tab: ${e.message}` }));
  if (msg.type === "stop" && recorder?.state === "recording") recorder.stop();
  if (msg.type === "check") check(msg.kind, msg.value, msg.installId);
});

async function record(streamId, installId) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } },
  });

  // Chrome mutes a captured tab, so play its sound back to the user.
  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  source.connect(ctx.destination);

  const analyser = ctx.createAnalyser();
  source.connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  let peak = 0;
  const listen = setInterval(() => {
    analyser.getFloatTimeDomainData(samples);
    for (const s of samples) peak = Math.max(peak, Math.abs(s));
  }, 100);

  const chunks = [];
  recorder = new MediaRecorder(stream, { mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: 64000 });
  recorder.ondataavailable = (e) => chunks.push(e.data);
  let started = 0;
  const limit = setTimeout(() => recorder.stop(), MAX_SECONDS * 1000);
  recorder.onstop = () => { // Stop button, time limit, or the tab was closed
    clearTimeout(limit);
    clearInterval(listen);
    stream.getTracks().forEach((t) => t.stop());
    ctx.close();
    const seconds = (Date.now() - started) / 1000;
    if (seconds < MIN_SECONDS) return report({ phase: "error", message: `Clip too small: ${Math.floor(seconds)} seconds. Record at least ${MIN_SECONDS} seconds.` });
    if (peak < SILENCE) return report({ phase: "error", message: "No sound was heard. Unmute the video, play it and try again." });
    check("voice", new Blob(chunks, { type: "audio/webm" }), installId);
  };
  recorder.start();
  started = Date.now();
  report({ phase: "recording", since: started, minSeconds: MIN_SECONDS, maxSeconds: MAX_SECONDS });
}

// ---------- the backend ----------

function file(field, blob, name) {
  const body = new FormData();
  body.append(field, blob, name);
  return { body, headers: {} }; // the browser sets the content type for files
}

const REQUESTS = { // what each kind of check sends, and where
  voice: async (blob) => ({ path: "/voice", ...file("audio", blob, "tab.webm") }),
  screenshot: async (dataUrl) => ({ path: "/screenshots", ...file("image", await (await fetch(dataUrl)).blob(), "snip.jpg") }),
  link: async (url) => ({ path: "/links", ...json({ url }) }),
  text: async ({ claim, news }) => ({ path: "/checks", ...json({ claim, news }) }),
};

// Every state carries the check's ID, so that background.js can cancel it and ignore what still arrives afterwards.
async function check(kind, value, installId) {
  const id = crypto.randomUUID();
  const checking = { phase: "checking", id, since: Date.now() };
  report(checking);
  try {
    const { path, body, headers } = await REQUESTS[kind](value);
    const onProgress = (progress) => report({ ...checking, ...progress });
    report({ phase: "done", id, result: await runCheck(path, { id, installId, body, headers, onProgress }) });
  } catch (e) {
    report({ phase: "error", id, message: e.message });
  }
}
