// Finds out whether the open tab shows a news article. All of it happens in the browser: nothing is sent or stored.
// Chrome only shows us the publishers' sites in manifest.json, and any other page after a click on the Check it icon there.

import { useEffect, useRef, useState } from "react";

const MIN_TEXT = 500; // characters, same as the backend. Less is a paywall, a video page or a list of headlines
const NEWS_TYPE = /^(\w+NewsArticle|NewsArticle)$/; // also ReportageNewsArticle and so on. Not "Article": Wikipedia uses that
const NOT_ONE_STORY = /^(search|topics?|tags?|sections?|category|categories|authors?|profile|live|live-news|videos?|watch|shorts|podcasts?|gallery|photos?)$/i;
const NEVER = ["youtube.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "reddit.com", "linkedin.com", "tiktok.com", "pinterest.com", "threads.net", "wikipedia.org", "github.com"];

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
    title: meta("og:title") || document.querySelector("h1")?.textContent.trim() || document.title,
    site: meta("og:site_name"),
    canonical: document.querySelector('link[rel="canonical"]')?.href ?? "",
    textLength: [...document.querySelectorAll("p")].reduce((sum, p) => sum + p.textContent.trim().length, 0),
  };
}

export function isArticle(url, page) {
  const { protocol, pathname } = new URL(url);
  if (!/^https?:$/.test(protocol) || NEVER.some((site) => isOn(hostOf(url), site))) return false;
  const parts = pathname.split("/").filter(Boolean);
  if (!parts.length || parts.some((p) => NOT_ONE_STORY.test(p)) || page.types.includes("LiveBlogPosting")) return false;
  const saysNews = page.types.some((t) => NEWS_TYPE.test(t)) || (page.ogType === "article" && Boolean(page.published));
  return saysNews && page.textLength >= MIN_TEXT;
}

// The page's own preferred address, without tracking codes. Only trusted when it is on the same site and isn't the home page.
export function addressOf(url, canonical) {
  if (!URL.canParse(canonical) || new URL(canonical).pathname === "/") return url;
  const [here, there] = [hostOf(url), hostOf(canonical)];
  return /^https?:/.test(canonical) && (isOn(here, there) || isOn(there, here)) ? canonical : url;
}

async function findArticle(tab) {
  if (!tab?.url) return null; // a site we can't see
  const url = tab.url.split("#")[0];
  let page;
  try {
    [{ result: page }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readPage });
  } catch {
    return null; // Chrome's own pages, PDFs and error pages can't be read, and are no articles
  }
  return page && isArticle(url, page) ? { page: url, url: addressOf(url, page.canonical), title: page.title, outlet: page.site } : null;
}

// Paused: the panel always shows the manual controls. To turn it on, also set PUBLISHER_SITES in vite.config.js to true.
const AUTO_DETECT = false;

const SECOND_LOOK = 1500; // milliseconds: sites that change pages without loading fill in their tags a little later
const PATIENCE = 1000; // ... and how long the last article may stay on screen while a slow page loads

// The article in this window's open tab, or null. "clicked" changes with every click on the icon, which can make a new site readable.
export function useArticle(clicked) {
  const [article, setArticle] = useState(null);
  const lastLook = useRef(0);

  useEffect(() => {
    if (!AUTO_DETECT) return;
    let windowId, again;
    async function look() {
      const mine = ++lastLook.current;
      const show = (found) => { if (mine === lastLook.current) setArticle((old) => (old?.page === found?.page && old?.title === found?.title ? old : found)); };
      const slow = setTimeout(() => show(null), PATIENCE);
      const [tab] = await chrome.tabs.query({ active: true, windowId });
      const found = await findArticle(tab);
      clearTimeout(slow);
      show(found);
    }
    const lookTwice = () => {
      look();
      clearTimeout(again);
      again = setTimeout(look, SECOND_LOOK);
    };
    const onActivated = (tab) => { if (tab.windowId === windowId) lookTwice(); };
    const onUpdated = (_, change, tab) => { if (tab.active && tab.windowId === windowId && (change.status || change.url)) lookTwice(); };

    let closed = false;
    chrome.windows.getCurrent().then((w) => {
      if (closed) return;
      windowId = w.id;
      chrome.tabs.onActivated.addListener(onActivated);
      chrome.tabs.onUpdated.addListener(onUpdated);
      lookTwice();
    });
    return () => {
      closed = true;
      lastLook.current++; // answers that are still on their way are ignored
      clearTimeout(again);
      chrome.tabs.onActivated.removeListener(onActivated);
      chrome.tabs.onUpdated.removeListener(onUpdated);
    };
  }, [clicked]);

  return article;
}
