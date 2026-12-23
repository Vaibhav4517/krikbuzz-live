const version = 'krikbuzz-v2'
self.addEventListener('install',e=>e.waitUntil(caches.open(version).then(cache=>
  cache.addAll(['/','/style.css','/score.js','/app.js','/stadium.webp','/manifest.webmanifest','/icon.svg','/icon192.png','/icon512.png']))))
self.addEventListener('activate',e=>e.waitUntil((async()=>{
  for (const name of await caches.keys()) {
    if (name.startsWith('krikbuzz-') && name!==version) await caches.delete(name)
  }
  await self.clients.claim()
})()))
self.addEventListener('fetch',e=>{
  const url = new URL(e.request.url)
  if(url.origin!==location.origin || url.pathname.startsWith('/api/') || e.request.method!=='GET') return
  e.respondWith(fetch(e.request).then(async response=>{
    if(response.ok) await (await caches.open(version)).put(e.request,response.clone())
    return response
  }).catch(()=>caches.match(e.request)))
})
self.addEventListener('push',e=>e.waitUntil(self.registration.showNotification('Wicket! • Krikbuzz Live',
  {body:e.data.text(),icon:'/icon192.png'})))
self.addEventListener('notificationclick',e=>{
  e.notification.close()
  e.waitUntil(clients.openWindow('/'))
})
