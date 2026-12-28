// Keeps the app shell available offline and shows alerts. Prices are never cached, so old prices can't look current.
const SHELL = 'plumbline-shell-1'
self.addEventListener('install', (e) => { self.skipWaiting(); e.waitUntil(caches.open(SHELL).then((c) => c.addAll(['/', '/icon.svg']))) })
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((k) => Promise.all(k.filter((x) => x !== SHELL).map((x) => caches.delete(x)))).then(() => self.clients.claim())))
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url)
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api') || u.pathname === '/ws') return
  e.respondWith(fetch(e.request).then((r) => { const c = r.clone(); if (r.ok) caches.open(SHELL).then((s) => s.put(e.request, c)); return r }).catch(() => caches.match(e.request).then((r) => r || caches.match('/'))))
})
self.addEventListener('push', (e) => { const d = e.data ? e.data.json() : {}; e.waitUntil(self.registration.showNotification(d.title || 'Plumbline', { body: d.body, icon: '/icon-192.png', data: d.url })) })
self.addEventListener('notificationclick', (e) => { e.notification.close(); e.waitUntil(self.clients.openWindow(e.notification.data || '/')) })
