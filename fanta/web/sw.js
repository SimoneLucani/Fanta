// Prima la rete (consiglio aggiornato), poi la copia salvata: la pagina si apre anche senza connessione.
const CACHE = "formazione-v1";

self.addEventListener("install", (e) => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET") return;
  e.respondWith(
    fetch(e.request)
      .then((risposta) => {
        const copia = risposta.clone();
        caches.open(CACHE).then((c) => c.put(e.request, copia));
        return risposta;
      })
      .catch(() => caches.match(e.request))
  );
});
