// Service worker: keeps a copy of the shelf for reading without a connection.
// The server puts "const VERSION = ..." in front, which changes with every release.

const CACHE = `booooks-${VERSION}`;
const OFFLINE_PAGE = "/static/offline.html";
const SYNC_RECORD = "/sync";
const BATCH = 4;

self.addEventListener("install", (event) => {
  const files = [OFFLINE_PAGE, `/static/app.css?v=${VERSION}`, `/static/app.js?v=${VERSION}`];
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(files)).then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name !== CACHE) await caches.delete(name);
      }
      await self.clients.claim();
      await sync();
    })(),
  );
});

self.addEventListener("message", (event) => {
  if (event.data === "sync") event.waitUntil(sync());
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (url.origin !== location.origin || url.pathname.startsWith("/files/")) return;
  if (request.mode === "navigate") {
    event.respondWith(request.method === "GET" ? openPage(request, url) : send(request));
  } else if (request.method === "GET" && isFile(url)) {
    event.respondWith(openFile(request));
  }
});

// Stylesheets, scripts, icons and covers: their address changes with their content.
function isFile(url) {
  return url.pathname.startsWith("/static/") || /^\/books\/\d+\/cover$/.test(url.pathname);
}

async function openFile(request) {
  const cache = await caches.open(CACHE);
  const stored = await cache.match(request);
  if (stored) return stored;
  try {
    const response = await fetch(request);
    if (response.status === 200) await cache.put(request, response.clone());
    return response;
  } catch (error) {
    const similar = await cache.match(request, { ignoreSearch: true });
    if (similar) return similar;
    throw error;
  }
}

// The address under which a page is stored, without what only matters once
function storedAddress(url) {
  if (/^\/books\/\d+$/.test(url.pathname) || url.pathname === "/authors") return url.pathname;
  if (url.pathname !== "/" || url.searchParams.has("q")) return null;
  const show = url.searchParams.get("show");
  return show ? `/?show=${encodeURIComponent(show)}` : "/";
}

async function openPage(request, url) {
  const cache = await caches.open(CACHE);
  const address = storedAddress(url);
  const stored = async () =>
    (address && (await cache.match(address))) || (await cache.match(OFFLINE_PAGE));
  let response;
  try {
    response = await fetch(request);
  } catch {
    return stored();
  }
  // The proxy answers, but the app does not.
  if ([502, 503, 504].includes(response.status) && address) return stored();
  // Whoever sees the login page is logged out: remove the private pages from the device.
  if (url.pathname === "/login" && response.status === 200) await forget();
  return response;
}

async function send(request) {
  try {
    return await fetch(request);
  } catch {
    return (await caches.open(CACHE)).match(OFFLINE_PAGE);
  }
}

async function forget() {
  const cache = await caches.open(CACHE);
  for (const request of await cache.keys()) {
    if (!new URL(request.url).pathname.startsWith("/static/")) await cache.delete(request);
  }
}

let running = null;
function sync() {
  running ??= download().catch(() => {}).finally(() => (running = null));
  return running;
}

// The server lists all pages with a version, so only what changed is loaded.
async function download() {
  const answer = await fetch("/sync", { redirect: "manual", cache: "no-store" });
  if (answer.type === "opaqueredirect") return forget();
  if (answer.status !== 200) return;
  const { pages, covers } = await answer.json();
  const cache = await caches.open(CACHE);
  const record = await cache.match(SYNC_RECORD);
  const known = record ? await record.json() : {};

  const wanted = new Set([...Object.keys(pages), ...covers, SYNC_RECORD]);
  for (const request of await cache.keys()) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/static/") && !wanted.has(url.pathname + url.search)) {
      await cache.delete(request);
    }
  }

  const outdated = [];
  for (const address of [...Object.keys(pages), ...covers]) {
    const current = known[address] === pages[address] && (await cache.match(address));
    if (!current) outdated.push(address);
  }
  while (outdated.length) {
    await Promise.all(
      outdated.splice(0, BATCH).map(async (address) => {
        const response = await fetch(address, { redirect: "manual", cache: "no-store" });
        if (response.status !== 200) return;
        await cache.put(address, response);
        if (address in pages) known[address] = pages[address];
      }),
    );
    // Saved after each step, as the browser may stop this at any time.
    await cache.put(SYNC_RECORD, new Response(JSON.stringify(known)));
  }
}
