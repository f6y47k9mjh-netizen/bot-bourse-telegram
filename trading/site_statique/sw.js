// Service worker : l'appli s'ouvre tout de suite, même sans réseau, puis se met à jour toute seule.
const CACHE = "signaux-v4";   // la page y range aussi sa prochaine version (fonction nouvellePage)
const COQUILLE = ["./", "inter.woff2", "inter-tight.woff2", "manifest.webmanifest", "icone-192.png", "icone-512.png", "apple-touch-icon.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(COQUILLE.map(f => new Request(f, {cache: "reload"})))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function garder(cle, r){   // une copie pour la prochaine fois, sauf une page d'erreur ou la page de connexion d'un wifi public
  if (r.ok && (!cle.endsWith(".json") || /json/.test(r.headers.get("content-type") || ""))) await (await caches.open(CACHE)).put(cle, r);
}
const reseau = (e, demande, cle) => fetch(demande).then(r => { e.waitUntil(garder(cle, r.clone())); return r; });

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url), racine = new URL("./", location).pathname;
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (e.request.mode === "navigate") {   // la page : celle déjà là tout de suite, la version en ligne prête pour la fois d'après
    if (url.pathname !== racine && url.pathname !== racine + "index.html") return;
    const enLigne = reseau(e, new Request("./", {cache: "no-cache"}), "./");
    e.waitUntil(enLigne.catch(() => {}));
    e.respondWith(caches.match("./").then(r => r || enLigne));
  } else if (url.search) return;
  else if (url.pathname.endsWith(".woff2")) e.respondWith(caches.match(e.request).then(r => r || reseau(e, e.request, url.href)));   // les polices ne changent jamais
  else e.respondWith(reseau(e, e.request, url.href).catch(() => caches.match(e.request).then(r => r || Response.error())));           // les prix : le réseau d'abord
});

// Notifications directes (Web Push) : envoyées par l'analyse sur GitHub, reçues même appli fermée.
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = {title: "Signaux", body: e.data ? e.data.text() : ""}; }
  e.waitUntil(self.registration.showNotification(d.title || "Signaux", {
    body: d.body || "", icon: "icone-192.png", badge: "icone-192.png", tag: d.tag || undefined, renotify: !!d.tag,
    data: {url: d.url || "./"}}));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil(self.clients.matchAll({type: "window", includeUncontrolled: true}).then(l => {
    for (const c of l) if ("focus" in c) return c.focus();
    return self.clients.openWindow(url);
  }));
});
