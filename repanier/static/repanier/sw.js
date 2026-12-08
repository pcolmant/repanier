// The cache version comes from the registration url (?v=N, injected from
// repanier.const.PREPARATION_SW_VERSION): bumping the constant swaps the
// cache on every client at the next page load.
const CACHE_NAME = "repanier-preparation-v" + (
  new URLSearchParams(self.location.search).get("v") || "1"
);
// A dying network can leave fetch() pending for a long time: give up on
// the network after this delay and serve the cached snapshot instead.
const SNAPSHOT_TIMEOUT_MS = 3000;

function fetchWithTimeout(request, timeoutMs) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("snapshot_timeout")), timeoutMs);
    fetch(request).then(
      (response) => {
        clearTimeout(timer);
        resolve(response);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      }
    );
  });
}
const PREPARATION_ASSETS = [
  "/static/repanier/css/preparation.css",
  "/static/repanier/js/preparation-offline.js",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(PREPARATION_ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);

  if (request.method !== "GET") {
    return;
  }
  if (url.pathname.includes("/sync/")) {
    return;
  }
  if (url.pathname.includes("/snapshot/")) {
    event.respondWith(
      fetchWithTimeout(request, SNAPSHOT_TIMEOUT_MS)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() =>
          caches.match(request).then((cached) =>
            cached ||
            // No cache either: answer a 503 so the page falls back to the
            // snapshot stored in IndexedDB instead of hanging.
            new Response(JSON.stringify({ error: "snapshot_unavailable" }), {
              status: 503,
              headers: { "Content-Type": "application/json" },
            })
          )
        )
    );
    return;
  }
  if (PREPARATION_ASSETS.includes(url.pathname)) {
    event.respondWith(
      caches.match(request).then((cached) =>
        cached ||
        fetch(request).then((response) => {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          return response;
        })
      )
    );
  }
});
