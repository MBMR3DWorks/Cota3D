const CACHE_NAME = "cota3d-lite-v10";
const ASSETS = [
  "./",
  "./index.html",
  "./style.css?v=10",
  "./app.js?v=10",
  "./i18n.js?v=10",
  "./blueprint.js?v=10",
  "./worker.js?v=10",
  "./manifest.json",
  "./logo.png",
  "./fonts/tecnico_regular.ttf",
  "./fonts/tecnico_bold.ttf",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Network-first strategy: always deliver fresh updates when online, seamless offline fallback when disconnected
self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(
    fetch(event.request)
      .then((resp) => {
        if (resp && resp.status === 200) {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
        }
        return resp;
      })
      .catch(() => caches.match(event.request))
  );
});
