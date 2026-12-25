import { json, runCheck } from "../backend.js";
import { getInstallId } from "../install.js";
import { allSources, latest, rechecksOf } from "./checks.js";

// Asks the backend for news that came out after the last look at this check. "following": the id, signal and onProgress of runCheck().
export async function requestRecheck(c, following) {
  const past = rechecksOf(c);
  return runCheck("/rechecks", {
    ...following,
    installId: await getInstallId(),
    ...json({
      input_type: c.input_type, query: c.query, article: c.article, claims: latest(c).claims,
      report: [c.summary, ...past.map((x) => x.updates)].flatMap((s) => s.facts.map((f) => f.text)),
      known_urls: [...allSources(c), ...c.factchecks, ...past.flatMap((x) => x.factchecks)].map((x) => x.url),
      checked_at: past.at(-1)?.checked_at ?? c.created_at,
    }),
  });
}
