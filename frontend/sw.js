// Service worker: guarda as páginas no aparelho para "Meus ingressos" abrir sem internet.
//
// - Páginas, CSS e JS do site: tenta a internet primeiro (para pegar a versão nova)
//   e, se não houver conexão, usa a cópia guardada.
// - Biblioteca do QR Code (CDN): usa a cópia guardada (ela nunca muda).
// - Respostas da API NÃO passam por aqui: os ingressos são guardados pela própria
//   página "Meus ingressos", separados por conta, e apagados ao sair.
//
// Ao mudar a lista abaixo, troque a VERSAO para os aparelhos baixarem de novo.
const VERSAO = "ticketdrop-v6";
const QR_LIB = "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js";
const ARQUIVOS = ["meus-ingressos.html", "index.html", "evento.html", "conta.html", "css/style.css", "js/api.js", "img/icone.svg", "img/icone-32.png", "img/icone-192.png", "manifest.webmanifest", "privacidade.html"];

self.addEventListener("install", (ev) => {
  ev.waitUntil(
    caches.open(VERSAO).then((cache) =>
      cache.addAll([...ARQUIVOS.map((a) => new URL(a, self.registration.scope).href), QR_LIB])
    ).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (ev) => {
  // Apaga as versões antigas
  ev.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n !== VERSAO).map((n) => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (ev) => {
  const req = ev.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  if (url.href === QR_LIB) {
    ev.respondWith(caches.match(QR_LIB).then((r) => r || fetch(req)));
    return;
  }
  if (url.origin !== self.location.origin) return; // API e outros sites: direto na internet

  ev.respondWith(
    fetch(req)
      .then((resposta) => {
        if (resposta.ok) {
          const copia = resposta.clone();
          caches.open(VERSAO).then((cache) => cache.put(req, copia));
        }
        return resposta;
      })
      .catch(() => caches.match(req, { ignoreSearch: req.mode === "navigate" }))
  );
});
