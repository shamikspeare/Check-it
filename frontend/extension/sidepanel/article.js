// Finds out whether the open tab shows a news article. All of it happens in the browser: nothing is sent or stored.
// Chrome shows us the news sites in manifest.json. It shows other sites after the user allowed all sites on the start
// screen, or for one page after a click on the Check it icon there.

import { useEffect, useRef, useState } from "react";
import { usePermission } from "./permission.js";

const MIN_TEXT = 500; // characters, same as the backend. Less is a paywall, a video page or a list of headlines
const NEWS_TYPE = /^(\w+NewsArticle|NewsArticle)$/; // also ReportageNewsArticle and so on. Not "Article": Wikipedia uses that
const NOT_ONE_STORY = /^(search|topics?|tags?|sections?|category|categories|authors?|profile|live|live-news|videos?|watch|shorts|podcasts?|gallery|photos?|about|about-us|contact|account|subscribe|newsletters?|e-edition|privacy|terms)$/i;
const NEVER = ["youtube.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "reddit.com", "linkedin.com", "tiktok.com", "pinterest.com", "threads.net", "wikipedia.org", "github.com", "duckduckgo.com", "flipkart.com"];
const NEVER_ANYWHERE = /(^|\.)(google|bing|yandex|amazon|ebay)\.[a-z.]+$/; // search and shops, which have an address in every country

// The news sites in manifest.json. There a page needs less proof, because not all of them say "NewsArticle" or give a date.
const NEWS_SITES = (globalThis.chrome?.runtime?.getManifest().host_permissions ?? []).flatMap((p) => /^https?:\/\/\*\.([^/]+)\/\*$/.exec(p)?.[1] ?? []);
const STORY_NAME = /(\w+-){3,}\w+|\d{6,}/; // an article's address holds its headline or a long number, a section's address doesn't

const hostOf = (url) => new URL(url).hostname.replace(/^www\./, "");
const isOn = (host, site) => host === site || host.endsWith(`.${site}`);

// Runs inside the page, so it can't use anything defined outside it.
export function readPage() {
  const meta = (name) => document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.content?.trim() ?? "";
  const types = [];
  for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
    let data;
    try { data = JSON.parse(script.textContent); } catch { continue; } // the site's own mistake: its other tags still count
    // only what the page itself is, not the articles it lists
    for (const item of [data].flat().flatMap((d) => [d, ...[d?.["@graph"] ?? []].flat()])) types.push(...[item?.["@type"] ?? []].flat());
  }
  return {
    types,
    ogType: meta("og:type").toLowerCase(),
    published: meta("article:published_time"),
    href: location.href,
    loaded: performance.getEntriesByType("navigation")[0]?.name ?? location.href, // differs from href if the page moved on without loading
    title: meta("og:title") || document.querySelector("h1")?.textContent.trim() || document.title,
    site: meta("og:site_name"),
    canonical: document.querySelector('link[rel="canonical"]')?.href ?? "",
    textLength: Math.max(
      [...document.querySelectorAll("p")].reduce((sum, p) => sum + p.textContent.trim().length, 0),
      ...[...document.querySelectorAll('[itemprop="articleBody"]')].map((e) => e.textContent.trim().length), // sites without <p>
    ),
    loading: document.readyState === "loading",
  };
}

export function isArticle(url, page) {
  const { protocol, pathname } = new URL(url);
  const host = hostOf(url);
  if (!/^https?:$/.test(protocol) || NEVER.some((site) => isOn(host, site)) || NEVER_ANYWHERE.test(host)) return false;
  const parts = pathname.split("/").filter(Boolean);
  if (!parts.length || parts.some((p) => NOT_ONE_STORY.test(p)) || page.types.includes("LiveBlogPosting")) return false;
  const saysArticle = page.ogType === "article" || page.types.includes("Article");
  const saysNews = page.types.some((t) => NEWS_TYPE.test(t)) || (page.ogType === "article" && Boolean(page.published))
    || (saysArticle && STORY_NAME.test(parts.at(-1)) && NEWS_SITES.some((site) => isOn(host, site)));
  return saysNews && page.textLength >= MIN_TEXT;
}

// The page's own preferred address, without tracking codes. Only trusted when it is on the same site and isn't the home page.
export function addressOf(url, canonical) {
  if (!URL.canParse(canonical) || new URL(canonical).pathname === "/") return url;
  const [here, there] = [hostOf(url), hostOf(canonical)];
  return /^https?:/.test(canonical) && (isOn(here, there) || isOn(there, here)) ? canonical : url;
}

// Some sites open the next page without loading it. Until they update their tags, those still describe an earlier page.
export function isOutdated(url, { loaded, canonical }) {
  if (!URL.canParse(loaded) || !URL.canParse(canonical)) return false;
  const [here, first, tags] = [url, loaded, canonical].map((u) => new URL(u).pathname.replace(/\/$/, ""));
  return here !== first && here !== tags;
}

// The article, null when there is none, or undefined when the page is still loading and may yet turn out to be one.
async function findArticle(tab) {
  if (!tab?.url) return null; // a site we can't see
  let page;
  try { // immediately: Chrome would otherwise wait for the whole page, and one ad that hangs can keep that from ever ending
    [{ result: page }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readPage, injectImmediately: true });
  } catch {
    return null; // Chrome's own pages, PDFs and error pages can't be read, and are no articles
  }
  if (!page) return null;
  const url = page.href.split("#")[0]; // not tab.url: the tab may have moved on since we asked for it
  return isArticle(url, page) && !isOutdated(url, page) ? { page: url, url: addressOf(url, page.canonical), title: page.title, outlet: page.site } : page.loading ? undefined : null;
}

const ALL_SITES = { origins: ["https://*/*", "http://*/*"] }; // optional_host_permissions in manifest.json

export const useAllSites = () => usePermission(ALL_SITES);

const LATER_LOOKS = [500, 1500, 4000, 8000, 15000]; // milliseconds: slow sites, and those that change pages without loading, fill in their tags later
const PATIENCE = 1000; // ... and how long the last article may stay on screen while a slow page loads

// The article in this window's open tab, or null. It looks again whenever the tab, its address or one of these changes: "clicked"
// (every click on the icon, which can make a new site readable), "idle" (back on the start screen) and "allSites".
export function useArticle(clicked, idle, allSites) {
  const [article, setArticle] = useState(null);
  const lastLook = useRef(0);

  useEffect(() => {
    let windowId, later = [];
    async function look() {
      const mine = ++lastLook.current;
      const show = (found) => { if (mine === lastLook.current) setArticle((old) => (old?.page === found?.page && old?.title === found?.title ? old : found)); };
      const [tab] = await chrome.tabs.query({ active: true, windowId });
      const slow = setTimeout(() => { // the page is still loading. The article on screen only stays if it is the one that loads again
        if (mine === lastLook.current) setArticle((old) => (old && old.page === tab?.url?.split("#")[0] ? old : null));
      }, PATIENCE);
      const found = await findArticle(tab);
      if (found === undefined) return; // the next look knows more
      clearTimeout(slow);
      show(found);
    }
    const keepLooking = () => {
      look();
      later.forEach(clearTimeout);
      later = LATER_LOOKS.map((wait) => setTimeout(look, wait));
    };
    const onActivated = (tab) => { if (tab.windowId === windowId) keepLooking(); };
    const onUpdated = (_, change, tab) => { if (tab.active && tab.windowId === windowId && (change.status || change.url)) keepLooking(); };
    const onFocus = (id) => { if (id === windowId) keepLooking(); };
    const onVisible = () => { if (!document.hidden) keepLooking(); };

    let closed = false;
    chrome.windows.getCurrent().then((w) => {
      if (closed) return;
      windowId = w.id;
      chrome.tabs.onActivated.addListener(onActivated);
      chrome.tabs.onUpdated.addListener(onUpdated);
      chrome.windows.onFocusChanged.addListener(onFocus);
      document.addEventListener("visibilitychange", onVisible);
      keepLooking();
    });
    return () => {
      closed = true;
      lastLook.current++; // answers that are still on their way are ignored
      later.forEach(clearTimeout);
      chrome.tabs.onActivated.removeListener(onActivated);
      chrome.tabs.onUpdated.removeListener(onUpdated);
      chrome.windows.onFocusChanged.removeListener(onFocus);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [clicked, idle, allSites]);

  return article;
}
