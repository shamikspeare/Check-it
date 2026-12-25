// Sends checks to the backend and follows them while they run.

const API = "http://localhost:8000";
const POLL = 700; // milliseconds between two looks at the progress

// Runs one check and gives back its result. "id" names it, for the progress and for cancelCheck().
// onProgress gets { text, done }: what the backend is doing now, and how far it is in percent.
export async function runCheck(path, { id, installId, body, headers, signal, onProgress }) {
  const ids = { "X-Install-ID": installId };
  let running = true;
  const look = async () => {
    const res = await fetch(`${API}/progress/${id}`, { headers: ids }).catch(() => null); // backend off: the check itself reports that
    if (!running) return;
    if (res?.ok) onProgress(await res.json()); // not ok: the check hasn't started yet, or has just ended
    setTimeout(() => running && look(), POLL);
  };
  setTimeout(() => running && look(), POLL / 2);

  try {
    const res = await fetch(API + path, { method: "POST", headers: { ...headers, ...ids, "X-Check-ID": id }, body, signal }).catch((e) => {
      throw e.name === "AbortError" ? e : new Error(`Can't reach the backend at ${API}. Is it running?`);
    });
    const text = await res.text();
    if (!res.ok) throw new Error(errorText(res.status, text));
    return JSON.parse(text);
  } finally {
    running = false;
  }
}

// Tells the backend to stop at its next step. A check that has just ended can't be stopped any more, and that is fine.
export async function cancelCheck(id, installId) {
  await fetch(`${API}/progress/${id}`, { method: "DELETE", headers: { "X-Install-ID": installId } })
    .catch(() => console.warn("The backend is off, so there is nothing to cancel."));
}

export const json = (data) => ({ body: JSON.stringify(data), headers: { "Content-Type": "application/json" } });

function errorText(status, text) {
  try {
    const { detail } = JSON.parse(text);
    if (typeof detail === "string") return detail;
  } catch { /* not JSON: a crash in the backend, shown as is below */ }
  return `Backend error ${status}: ${text.slice(0, 300)}`;
}
