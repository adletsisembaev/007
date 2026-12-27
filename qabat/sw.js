const V='temir-qabat-9ef7134a79',F=["./", "icon.png", "manifest.webmanifest"];
self.addEventListener('install',e=>e.waitUntil(caches.open(V).then(c=>c.addAll(F.map(u=>new Request(u,{cache:'reload'})))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x.startsWith('temir-qabat-')&&x!==V).map(x=>caches.delete(x)))).then(()=>self.clients.claim())));
const old=q=>caches.open(V).then(c=>c.match(q,{ignoreSearch:true}));
self.addEventListener('fetch',e=>{if(e.request.method!=='GET'||!e.request.url.startsWith(self.registration.scope))return;
  const u=e.request.url.split('#')[0].split('?')[0];
  e.respondWith((async()=>{const had=await old(u),net=fetch(u,{cache:'no-cache'}).then(async r=>{if(r.ok){const c=await caches.open(V);await c.put(u,r.clone());}return r;});
    if(!had)return net;net.catch(()=>{});return Promise.race([net.catch(()=>had),new Promise(r=>setTimeout(()=>r(had),6000))]);})());});
