/* Radar PS6 — service worker.
   E' quello che rende l'app un'app: la tiene in memoria sul telefono, cosi' si apre
   subito e funziona anche senza rete, mostrando l'ultimo controllo salvato.

   Regola: le cose che cambiano (la pagina e i dati) si chiedono prima alla rete e,
   se la rete non c'e', si prendono dalla memoria. Le cose che non cambiano (icone,
   caratteri) si prendono dalla memoria e basta.

   Se un giorno modifichi la pagina e sul telefono vedi ancora quella vecchia,
   cambia il numero qui sotto (v1 -> v2) e ricarica: ripulisce tutto. */
const VERSIONE = 'radar-ps6-v1';
const GUSCIO = [
  './',
  './index.html',
  './manifest.webmanifest',
  './icona-192.png',
  './icona-512.png',
  './icona-maskable-512.png',
  './icona-apple-180.png'
];

self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(VERSIONE)
      // addAll fallisce tutto se un solo file manca: li aggiungo uno per uno
      .then(c => Promise.all(GUSCIO.map(u => c.add(u).catch(() => null))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(k => Promise.all(k.filter(n => n !== VERSIONE).map(n => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

/* chiave: con quale nome tenere la risposta in memoria.
   Serve perche' la pagina chiede «dati.json?t=1733603...», con un numero sempre
   diverso per saltare la cache del browser: senza una chiave fissa, in memoria non
   lo ritroveremmo mai e senza rete l'app resterebbe vuota.
   riserva: cosa dare indietro se non c'e' ne' rete ne' copia salvata. */
function dallaRetePoiMemoria(req, chiave, riserva) {
  const k = chiave || req;
  return fetch(req)
    .then(r => {
      if (r && r.ok) {
        const copia = r.clone();
        caches.open(VERSIONE).then(c => c.put(k, copia)).catch(() => {});
      }
      return r;
    })
    .catch(() => caches.match(k, { ignoreSearch: true })
      .then(r => r || (riserva ? caches.match(riserva) : undefined)));
}

function dallaMemoriaPoiRete(req) {
  return caches.match(req).then(r => {
    const rete = fetch(req).then(x => {
      if (x && (x.ok || x.type === 'opaque')) {
        const copia = x.clone();
        caches.open(VERSIONE).then(c => c.put(req, copia)).catch(() => {});
      }
      return x;
    }).catch(() => null);
    return r || rete;
  });
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);

  // i dati: sempre gli ultimi se c'e' rete, altrimenti l'ultimo controllo salvato.
  // Si tengono in memoria sotto l'indirizzo pulito, senza il «?t=...».
  if (url.pathname.endsWith('dati.json')) {
    e.respondWith(dallaRetePoiMemoria(req, new Request(url.origin + url.pathname)));
    return;
  }

  // la pagina: sempre l'ultima versione se c'e' rete, altrimenti quella salvata
  if (req.mode === 'navigate' || url.pathname.endsWith('/') ||
      url.pathname.endsWith('index.html')) {
    e.respondWith(dallaRetePoiMemoria(req, null, './index.html'));
    return;
  }

  // icone, caratteri e il resto: dalla memoria, cosi' l'app si apre all'istante
  if (url.origin === location.origin ||
      url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    e.respondWith(dallaMemoriaPoiRete(req));
  }
});
