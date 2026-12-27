// Offline support for the ecosystem pages.
// Network first, so readers get the weekly refresh whenever they are online. The saved copy is
// used only when the network fails, or takes longer than NETWORK_WAIT_MS.
//
// When you add or remove a page, update PAGES. A path here that does not exist stops the worker
// from installing. Content edits need no change: saved copies are replaced on each visit.
const PREFIX = "focus-ecosystem-";
const CACHE = PREFIX + "v3";
const NETWORK_WAIT_MS = 2000;

const PAGES = [
  "./",
  "focus-index.html",
  "focus-columns.html",
  "focus-landscape.html",
  "FOCUS-Readiness-Landscape.html",
  "index.md",
  "focus-index.md",
  "data/columns.json",
  "data/column-synonyms.json",
  "design/bf.css",
  "design/bf.js",
  "assets/agent-toggle.js",
  "assets/pwa.js",
  "manifest.webmanifest",
  "icons/icon-192.png",
];
// Served from the focus repo on the same origin, so a failure here must not block install.
const LOGO = "/focus/assets/nelford-consulting-logo.png";

const SCOPE = new URL(self.registration.scope);

// These are static files, so query strings (?v=1, ?mode=machine) never change the content.
function cacheKey(url) {
  const key = new URL(url);
  key.search = "";
  key.hash = "";
  if (key.href === new URL("index.html", SCOPE).href) return SCOPE.href;
  return key.href;
}

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    const fresh = (path) => new Request(new URL(path, SCOPE), { cache: "reload" });
    await cache.addAll(PAGES.map(fresh));
    await cache.add(fresh(LOGO)).catch(() => {});
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    // Other sites share this origin and its cache storage. Delete only our own old caches.
    const names = await caches.keys();
    await Promise.all(names.filter((n) => n.startsWith(PREFIX) && n !== CACHE).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== SCOPE.origin) return;
  if (!url.pathname.startsWith(SCOPE.pathname) && url.pathname !== LOGO) return;

  const key = cacheKey(request.url);
  const network = fetch(request).then(async (response) => {
    if (response.status === 200) {
      const copy = response.clone();
      const cache = await caches.open(CACHE);
      await cache.put(key, copy).catch(() => {});
    }
    return response;
  });
  event.waitUntil(network.catch(() => {}));
  event.respondWith(respond(request, key, network));
});

async function respond(request, key, network) {
  const cache = await caches.open(CACHE);
  const saved = await cache.match(key);
  try {
    if (!saved) return await network;
    const timeout = new Promise((resolve) => setTimeout(resolve, NETWORK_WAIT_MS, saved));
    return await Promise.race([network, timeout]);
  } catch (err) {
    if (saved) return saved;
    if (request.mode === "navigate") return offlinePage();
    throw err;
  }
}

function offlinePage() {
  return new Response(
    `<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Offline</title><body style="font:17px/1.5 -apple-system,sans-serif;margin:3rem 1.5rem">
<h1>You are offline</h1><p>This page has not been saved on this device. <a href="${SCOPE.pathname}">Open the FOCUS ecosystem index</a>.</p>`,
    { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } },
  );
}
