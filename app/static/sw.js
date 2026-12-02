const CACHE='realstate-react-ckb-v2';
const SHELL=['/','/static/styles.css','/static/app.js','/static/icon.svg','/manifest.webmanifest'];
self.addEventListener('install',ev=>ev.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL))));
self.addEventListener('activate',ev=>ev.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k!==CACHE).map(k=>caches.delete(k))))));
self.addEventListener('fetch',ev=>{const u=new URL(ev.request.url);if(ev.request.method==='GET'&&u.origin===self.location.origin&&SHELL.includes(u.pathname)){ev.respondWith(fetch(ev.request).catch(()=>caches.match(ev.request)));}});
