// Lets the dashboard be installed and start without a connection. Only the program
// itself is kept: answers of the API can be private and would be out of date.
const CACHE = 'autopromptix-v1'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add('/')))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((n) => n !== CACHE).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  )
})

const keep = async (key, response) => {
  if (response.ok) await (await caches.open(CACHE)).put(key, response.clone())
  return response
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin) return

  if (request.mode === 'navigate' && !url.pathname.startsWith('/api/')) {
    // Every page is the same file. The newest one, if the server answers.
    event.respondWith(
      fetch(request)
        .then((response) => keep('/', response))
        .catch(async () => (await caches.match('/')) ?? Response.error()),
    )
  } else if (url.pathname.startsWith('/assets/')) {
    // Their names change with their content, so a kept one is never out of date.
    event.respondWith(
      caches.match(request).then((kept) => kept ?? fetch(request).then((r) => keep(request, r))),
    )
  }
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = event.notification.data?.url ?? '/'
  event.waitUntil(
    self.clients.matchAll({ type: 'window' }).then(async (windows) => {
      if (!windows.length) return self.clients.openWindow(url)
      await windows[0].focus()
      return windows[0].navigate(url)
    }),
  )
})
