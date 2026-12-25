// The random ID that stands for this user. There is no login: the server stores only this ID, never what was checked.
// It stays until the extension is removed.

export async function getInstallId() {
  const saved = await chrome.storage.local.get("installId");
  if (saved.installId) return saved.installId;
  const installId = crypto.randomUUID();
  await chrome.storage.local.set({ installId });
  return installId;
}
