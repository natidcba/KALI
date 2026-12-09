// Offline app shell. NEVER caches /api/ (commands, results, history and memory must always be live).
const CACHE = 'kali-shell-v1';
const SHELL = ['/app/', '/app/app.css', '/app/js/app.js', '/app/js/api.js', '/app/js/crypto.js', '/app/js/theme.js', '/app/js/voice.js', '/app/js/format.js', '/app/icon.svg'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !u.pathname.startsWith('/app/')) return;   // API + everything else: straight to network
  e.respondWith(fetch(e.request).then((r) => { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); return r; }).catch(() => caches.match(e.request)));
});
