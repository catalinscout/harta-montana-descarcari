// Ține pe telefon doar aplicația. Hărțile sunt păstrate separat de modulul „pachete”.
const NUME = "aplicatie-__VERSIUNE__";
const FISIERE = __FISIERE__;
self.addEventListener("install", (e) => e.waitUntil(
  caches.open(NUME).then((c) => c.addAll(FISIERE.map((f) => new Request(f, { cache: "reload" }))))));
self.addEventListener("activate", (e) => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k.startsWith("aplicatie-") && k !== NUME) await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin || e.request.headers.has("range")) return;
  if (/\/(3d\.html|apk(\.html)?|t(\.html)?)$/.test(u.pathname)) return; // pagina 3D din cadru și linkul de descărcare: altfel ar primi aplicația însăși
  e.respondWith((async () => {
    const c = await caches.open(NUME);
    const gasit = await c.match(e.request.mode === "navigate" ? "./" : e.request, { ignoreSearch: true });
    return gasit ?? fetch(e.request);
  })());
});
self.addEventListener("message", (e) => { if (e.data === "actualizeaza") self.skipWaiting(); });
