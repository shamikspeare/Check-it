import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The builds replace everything in frontend/dist/website (served by the backend) and frontend/dist/chrome (loaded in Chrome).
// Don't edit those two folders by hand. The extension's file names never change, because manifest.json refers to them.
// The website's names carry a code that changes with the content, so browsers never show an old saved copy.

const OUTPUT = { web: "website", extension: "chrome" };

const INPUTS = {
  web: ["index.html"],
  extension: ["sidepanel.html", "dashboard.html", "offscreen.html", "background.js", "homepage.js"],
};

// Paused together with AUTO_DETECT in extension/sidepanel/article.js, so the extension doesn't ask for access to news sites.
const PUBLISHER_SITES = false;

// The side panel may only look for articles on the publishers' own sites. They are added to the built manifest.json here,
// so that they are always the ones in the backend's list (plus second addresses, such as bbc.com, from logos.json).
const publisherSites = (outDir) => ({
  name: "publisher-sites",
  closeBundle() {
    const read = (path) => JSON.parse(readFileSync(resolve(import.meta.dirname, path), "utf8"));
    const homes = read("../backend/app/core/publishers.json").map((p) => new URL(p.home).hostname.replace(/^www\./, ""));
    const hosts = new Set([...homes, ...read("extension/report/logos.json").flatMap((l) => l.hosts)]);
    const manifest = read("extension/public/manifest.json");
    manifest.host_permissions.push(...[...hosts].sort().map((host) => `https://*.${host}/*`));
    writeFileSync(resolve(outDir, "manifest.json"), JSON.stringify(manifest, null, 2));
  },
});

export default defineConfig(({ mode }) => {
  if (!INPUTS[mode]) throw new Error("Use --mode web or --mode extension");
  const name = mode === "web" ? "[name]-[hash]" : "[name]";
  const root = resolve(import.meta.dirname, mode);
  const outDir = resolve(import.meta.dirname, "dist", OUTPUT[mode]);
  return {
    root,
    base: "./",
    plugins: [react(), PUBLISHER_SITES && mode === "extension" && publisherSites(outDir)],
    server: { fs: { allow: [import.meta.dirname] } },
    build: {
      outDir,
      emptyOutDir: true,
      minify: mode === "web",
      target: mode === "web" ? "baseline-widely-available" : "chrome116", // the extension's minimum Chrome version
      modulePreload: false,
      rollupOptions: {
        input: INPUTS[mode].map((file) => resolve(root, file)),
        output: {
          entryFileNames: `${name}.js`,
          chunkFileNames: `${name}.js`,
          assetFileNames: ({ names }) => `${names[0].endsWith(".woff2") ? "fonts/" : ""}${name}[extname]`,
        },
      },
    },
  };
});
