const version = 'krikbuzz-v5'
const shell = ['/','/style.css','/score.js','/app.js','/stadium.webp','/manifest.webmanifest','/icon.svg','/icon192.png','/icon512.png']
self.addEventListener('install',e=>e.waitUntil((async()=>{
  const cache=await caches.open(version)
  await cache.addAll(shell.map(path=>new Request(path,{cache:'reload'})))
  await self.skipWaiting()
})()))
self.addEventListener('activate',e=>e.waitUntil((async()=>{
  for (const name of await caches.keys()) {
    if (name.startsWith('krikbuzz-') && name!==version) await caches.delete(name)
  }
  await self.clients.claim()
})()))
self.addEventListener('fetch',e=>{
  const url = new URL(e.request.url)
  if(url.origin!==location.origin || !shell.includes(url.pathname) || e.request.method!=='GET') return
  // Keep one complete release together, including when launched via a shortcut.
  e.respondWith((async()=>{
    const cache=await caches.open(version)
    return await cache.match(url.pathname) || fetch(e.request)
  })())
})
self.addEventListener('push',e=>{
  let message
  try{message=e.data.json()}catch{message={body:e.data?.text()}}
  e.waitUntil(self.registration.showNotification(message.title||'Wicket! · Krikbuzz Live',
    {body:message.body,tag:'wicket-'+message.seq,icon:'/icon192.png'}))
})
self.addEventListener('notificationclick',e=>{
  e.notification.close()
  e.waitUntil((async()=>{
    const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true})
    const match=windows.find(w=>new URL(w.url).pathname==='/')
    if(!match)return self.clients.openWindow('/#match')
    await match.focus()
    match.postMessage({type:'show-match'})
  })())
})
