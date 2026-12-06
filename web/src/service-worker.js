const version = /* CACHE_VERSION */;
const shell = /* SHELL_FILES */;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(version).then((cache) => cache.addAll(shell)));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys
      .filter((key) => key.startsWith("jarvis-shell-") && key !== version)
      .map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !shell.includes(url.pathname)) {
    return;
  }
  if (event.request.mode === "navigate") {
    event.respondWith(fetch(event.request).catch(async () => (await caches.open(version)).match("/")));
    return;
  }
  event.respondWith(caches.open(version).then(async (cache) =>
    (await cache.match(url.pathname)) || fetch(event.request)));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const view = event.notification.data?.view;
  const path = view === "today" ? "/?view=today" : view === "review" ? "/?view=goals&tab=reviews" : view === "money" ? "/?view=money" : "/";
  event.waitUntil(self.clients.openWindow(path));
});
