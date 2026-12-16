// Prima la rete (consiglio aggiornato), poi la copia salvata: la pagina si apre anche senza connessione.
// "no-cache": il browser chiede sempre al sito se c'è una versione nuova (se non è cambiata la risposta è
// minima), invece di riusare per qualche minuto la copia che ha già: GitHub Pages la considera valida
// per 10 minuti, e subito dopo un aggiornamento si vedrebbe ancora il consiglio di prima.
const CACHE = "formazione-v1";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== self.location.origin) return;
  e.respondWith(
    fetch(e.request.url, { cache: "no-cache", credentials: "same-origin" })
      .then((risposta) => {
        // Una pagina aperta direttamente non può ricevere una risposta arrivata dopo un reindirizzamento.
        if (risposta.redirected) return Response.redirect(risposta.url, 302);
        if (risposta.ok) {
          const copia = risposta.clone();
          caches.open(CACHE).then((c) => c.put(e.request, copia));
        }
        return risposta;
      })
      .catch(() => caches.match(e.request))
  );
});
