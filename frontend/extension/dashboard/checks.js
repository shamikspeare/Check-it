// Reading one saved check: its first result, plus any rechecks added later.

import { verdict } from "../scores.jsx";

export const KINDS = { voice: "Video", text: "Text", link: "Article", screenshot: "Screenshot" };

export const rechecksOf = (c) => c.rechecks ?? [];
export const latest = (c) => rechecksOf(c).at(-1) ?? c; // the newest scores
export const allSources = (c) => [...rechecksOf(c).toReversed().flatMap((x) => x.sources), ...c.sources]; // newest first
export const titleOf = (c) => c.article?.title ?? c.claim;
export const verdictOf = (c) => verdict(latest(c).truth);

export const day = (iso) => new Date(iso).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
export const time = (iso) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
