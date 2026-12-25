// The user's history. It is kept in Chrome on this computer, never on the server: one entry per check, named "check:<id>".
// It survives refreshes, restarts and extension updates. It is deleted when the extension is removed.

export const CHECK = "check:";

export const saveCheck = (result) => chrome.storage.local.set({ [CHECK + result.id]: result });

export async function loadChecks() { // newest first
  const all = await chrome.storage.local.get(null);
  return Object.keys(all).filter((k) => k.startsWith(CHECK)).map((k) => all[k])
    .sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
}

export const foundNews = (recheck) => recheck.sources.length > 0 || recheck.factchecks.length > 0;

// Adds a recheck to a saved check. The first result is never changed. Two "nothing new" in a row are kept as one.
export async function saveRecheck(id, recheck) {
  const key = CHECK + id;
  const { [key]: check } = await chrome.storage.local.get(key);
  const rechecks = check.rechecks ?? [];
  if (rechecks.length && !foundNews(rechecks.at(-1)) && !foundNews(recheck)) rechecks.pop();
  await chrome.storage.local.set({ [key]: { ...check, rechecks: [...rechecks, recheck] } });
}
