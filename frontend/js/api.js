// Endereço da API.
// No seu computador (Live Server) usa o servidor local; hospedado, usa a API da Render.
// Depois de criar a API na Render, troque o endereço de produção abaixo.
const API_PRODUCAO = "https://ticketdrop-api.onrender.com";
const API = ["localhost", "127.0.0.1"].includes(location.hostname) ? "http://127.0.0.1:8000" : API_PRODUCAO;

const Auth = {
  get token() { return localStorage.getItem("token"); },
  get usuario() { try { return JSON.parse(localStorage.getItem("usuario")); } catch { return null; } },
  async entrar(token) {
    localStorage.setItem("token", token);
    const eu = await api("/auth/eu");
    localStorage.setItem("usuario", JSON.stringify(eu));
    return eu;
  },
  sair() {
    localStorage.removeItem("token");
    localStorage.removeItem("usuario");
    // Apaga os ingressos guardados para uso sem internet (o aparelho pode ser de outra pessoa)
    Object.keys(localStorage).filter((k) => k.startsWith("ingressos:")).forEach((k) => localStorage.removeItem(k));
    location.href = "index.html";
  },
};

// Guarda as páginas no aparelho para "Meus ingressos" abrir mesmo sem internet (veja sw.js)
if ("serviceWorker" in navigator) {
  addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => {}));
}

// ---------- Rodapé (o mesmo em todas as páginas) ----------
document.addEventListener("DOMContentLoaded", () => {
  if (document.querySelector(".rodape")) return;
  const rodape = document.createElement("footer");
  rodape.className = "rodape";
  rodape.innerHTML =
    '<div class="in rodape-principal">' +
      '<div class="rodape-marca"><a class="marca" href="index.html">TicketDrop</a>' +
        "<p>Compre ingressos e apresente o QR Code na entrada, até sem internet.</p></div>" +
      '<nav aria-label="Rodapé"><strong>Ajuda</strong><a href="privacidade.html">Privacidade e termos de uso</a><a href="privacidade.html#contato">Contato</a></nav>' +
      '<p class="rodape-creditos">© ' + new Date().getFullYear() + " TicketDrop · Projeto de Luiz Gustavo e Mariana Abrantes</p>" +
    "</div>";
  document.body.appendChild(rodape);
});

// ---------- Convite para instalar como aplicativo ----------
// O navegador avisa (beforeinstallprompt) quando o site pode ser instalado. Isso
// acontece no Chrome, Edge e Android; no iPhone, a instalação é pelo menu Compartilhar.
const ESPERA_CONVITE = 14 * 24 * 3600e3; // depois de "Agora não", volta a convidar em 14 dias
addEventListener("beforeinstallprompt", (ev) => {
  ev.preventDefault();
  const dispensado = Number(localStorage.getItem("instalar:dispensado") || 0);
  if (Date.now() - dispensado < ESPERA_CONVITE) return;
  mostrarConviteInstalar(ev);
});
addEventListener("appinstalled", () => {
  const convite = document.querySelector(".convite-app");
  if (convite) convite.remove();
});

function mostrarConviteInstalar(pedido) {
  if (document.querySelector(".convite-app") || !document.body) return;
  const el = document.createElement("aside");
  el.className = "convite-app";
  el.setAttribute("aria-label", "Instalar o aplicativo");
  el.innerHTML =
    '<img src="img/icone-192.png" alt="" width="44" height="44">' +
    '<div><b>Instale o TicketDrop</b><span>Abra mais rápido e mostre seus ingressos até sem internet.</span></div>' +
    '<div class="convite-botoes"><button type="button" class="btn" data-instalar>Instalar</button>' +
    '<button type="button" class="btn-texto" data-dispensar>Agora não</button></div>';
  document.body.appendChild(el);
  const fechar = () => { el.classList.add("saindo"); setTimeout(() => el.remove(), 250); };
  el.querySelector("[data-instalar]").onclick = async () => {
    pedido.prompt();
    const { outcome } = await pedido.userChoice;
    if (outcome !== "accepted") localStorage.setItem("instalar:dispensado", Date.now());
    fechar();
  };
  el.querySelector("[data-dispensar]").onclick = () => {
    localStorage.setItem("instalar:dispensado", Date.now());
    fechar();
  };
}

// corpo: objeto enviado como JSON. arquivo: Blob enviado como está (ex.: a imagem da capa).
async function api(caminho, { metodo = "GET", corpo, arquivo } = {}) {
  const headers = { "Content-Type": arquivo ? arquivo.type : "application/json" };
  if (Auth.token) headers.Authorization = "Bearer " + Auth.token;
  let r;
  try {
    r = await fetch(API + caminho, { method: metodo, headers, body: arquivo || (corpo ? JSON.stringify(corpo) : undefined) });
  } catch {
    throw new Error("Não foi possível falar com a API. Se ela estava parada, pode levar cerca de 1 minuto para acordar: tente de novo em instantes.");
  }
  if (r.status === 204) return null;
  const dados = await r.json().catch(() => null);
  if (r.status === 401 && Auth.token && caminho !== "/auth/login") {
    // Token expirado ou inválido: limpa a sessão e volta para o login
    localStorage.removeItem("token");
    localStorage.removeItem("usuario");
    location.href = "login.html";
    throw new Error("Sua sessão expirou. Entre novamente.");
  }
  if (!r.ok) {
    let msg = "Erro " + r.status;
    if (dados && typeof dados.detail === "string") msg = dados.detail;
    else if (dados && Array.isArray(dados.detail)) msg = dados.detail.map((d) => d.msg).join("; ");
    const erro = new Error(msg);
    erro.status = r.status;
    erro.esperar = Number(r.headers.get("Retry-After")) || 0; // segundos, quando a API pede para aguardar
    throw erro;
  }
  return dados;
}

const brl = (v) => Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const dataBR = (iso) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "long", timeStyle: "short" });
// "sex., 20/03 às 18:00", para avisos curtos
const dataCurtaBR = (iso) => {
  const d = new Date(iso);
  return d.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" }) + " às " + d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Categorias de evento ({valor: nome}), buscadas na API uma vez por sessão
async function categorias() {
  const guardado = sessionStorage.getItem("categorias");
  if (guardado) return JSON.parse(guardado);
  const lista = await api("/eventos/categorias");
  const mapa = Object.fromEntries(lista.map((c) => [c.valor, c.nome]));
  sessionStorage.setItem("categorias", JSON.stringify(mapa));
  return mapa;
}

// ---------- Cartão de evento (página inicial e página do organizador) ----------
// Usa a variável nomesCategoria ({valor: nome}) da página.
function canhoto(e) {
  if (!e.tipos_ingresso.length) return "<small>Ingressos</small><strong>Em breve</strong>";
  if (e.tipos_ingresso.every((t) => t.disponiveis <= 0)) return "<small>Ingressos</small><strong>Esgotado</strong>";
  // Só os ingressos que dá para comprar agora contam para o "a partir de"
  const aVenda = e.tipos_ingresso.filter((t) => t.disponiveis > 0 && (t.situacao_venda || "aberta") === "aberta");
  if (!aVenda.length) {
    const futuros = e.tipos_ingresso.filter((t) => t.situacao_venda === "em_breve").map((t) => t.vendas_inicio);
    if (!futuros.length) return "<small>Vendas</small><strong>Encerradas</strong>";
    const abre = futuros.sort((a, b) => new Date(a) - new Date(b))[0];
    return "<small>Vendas a partir de</small><strong>" + new Date(abre).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) + "</strong>";
  }
  const min = Math.min(...aVenda.map((t) => Number(t.preco)));
  if (min === 0 && aVenda.every((t) => Number(t.preco) === 0)) return "<small>Ingressos</small><strong>Grátis</strong>";
  return "<small>a partir de</small><strong>" + (min === 0 ? "Grátis" : brl(min)) + "</strong>";
}

function cartao(e, novo = false, ordem = 0) {
  // Cada cartão é um link para a página do evento (dá para abrir em nova aba e compartilhar)
  const capa = capaUrl(e);
  const categoria = e.categoria && nomesCategoria[e.categoria] ? '<span class="tag-categoria">' + esc(nomesCategoria[e.categoria]) + "</span>" : "";
  return '<a class="ingresso' + (capa ? " com-capa" : "") + (novo ? " entrando" : "") + '" href="evento.html?id=' + e.id + '" data-id="' + e.id + '"' + (novo ? ' style="animation-delay:' + Math.min(ordem, 8) * 45 + 'ms"' : "") + '>' +
    (capa ? '<img class="ing-capa" src="' + esc(capa) + '" alt="" loading="lazy">' : "") +
    '<div class="corpo">' + categoria + "<h2>" + esc(e.titulo) + '</h2><p class="meta">' + esc(e.local) + " · " + dataBR(e.data_hora) + "</p></div>" +
    '<div class="canhoto">' + canhoto(e) + "</div></a>";
}

// Estrelas de uma nota (ex.: 4 -> ★★★★☆) e a média em texto ("4,5")
const estrelas = (n) => "★★★★★".slice(0, Math.round(n)) + "☆☆☆☆☆".slice(0, 5 - Math.round(n));
const nota1 = (n) => Number(n).toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

// Link do Google Maps para o local de um evento
const mapaUrl = (local) => "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(local);

// Endereço completo da capa de um evento (ou null se ele não tiver capa)
const capaUrl = (e) => (e && e.capa_url ? API + e.capa_url : null);

// Reduz e comprime a imagem escolhida antes de enviar: no máximo 1600 px de largura, em JPEG.
// Assim uma foto de celular de 5 MB vira uns 200 KB, e o envio é rápido.
async function prepararCapa(arquivo) {
  if (!arquivo || !arquivo.type.startsWith("image/")) throw new Error("Escolha um arquivo de imagem (JPG, PNG ou WebP).");
  let imagem;
  try { imagem = await createImageBitmap(arquivo); } catch { throw new Error("Não foi possível abrir essa imagem."); }
  const escala = Math.min(1, 1600 / imagem.width);
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(imagem.width * escala);
  canvas.height = Math.round(imagem.height * escala);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff"; // PNG com fundo transparente não fica preto no JPEG
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(imagem, 0, 0, canvas.width, canvas.height);
  for (const qualidade of [0.85, 0.75, 0.6, 0.45]) {
    const blob = await new Promise((ok) => canvas.toBlob(ok, "image/jpeg", qualidade));
    if (blob && blob.size <= 1.8 * 1024 * 1024) return blob;
  }
  throw new Error("Essa imagem é grande demais, mesmo comprimida. Tente outra.");
}

// Endereço completo da foto de perfil (ou null se a pessoa não tiver foto)
const fotoUrl = (u) => (u && u.foto_url ? API + u.foto_url : null);

// Círculo com a inicial do nome e, por cima, a foto quando houver. Se a foto não
// carregar (ex.: sem internet), ela some e a inicial aparece.
function avatarHtml(u, classe = "") {
  const url = fotoUrl(u);
  return '<span class="avatar' + (classe ? " " + classe : "") + '" aria-hidden="true">' +
    esc(String(u.nome || "?").trim().charAt(0).toUpperCase()) +
    (url ? '<img src="' + esc(url) + '" alt="" loading="lazy" onerror="this.remove()">' : "") + "</span>";
}

// Recorta o centro da foto em um quadrado de no máximo 400 px, em JPEG, antes de enviar.
// Isso também tira os dados escondidos da foto (como o local onde ela foi tirada).
async function prepararFoto(arquivo) {
  if (!arquivo || !arquivo.type.startsWith("image/")) throw new Error("Escolha um arquivo de imagem (JPG, PNG ou WebP).");
  let imagem;
  try { imagem = await createImageBitmap(arquivo); } catch { throw new Error("Não foi possível abrir essa imagem."); }
  const lado = Math.min(imagem.width, imagem.height);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = Math.min(400, lado);
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(imagem, (imagem.width - lado) / 2, (imagem.height - lado) / 2, lado, lado, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((ok) => canvas.toBlob(ok, "image/jpeg", 0.85));
  if (!blob) throw new Error("Não foi possível preparar essa imagem.");
  return blob;
}

// Sem suporte a View Transitions entre páginas: usa uma animação simples de entrada.
if (!("onpagereveal" in window)) document.documentElement.classList.add("sem-vt");

function montarNav() {
  const u = Auth.usuario;
  let atual = location.pathname.split("/").pop() || "index.html";
  if (atual === "evento.html") atual = "index.html"; // a página de um evento fica dentro de "Eventos"
  const link = (href, txt) =>
    `<a href="${href}"${href === atual ? ' aria-current="page"' : ""}>${txt}</a>`;
  const links =
    link("index.html", "Eventos") +
    (u ? link("meus-ingressos.html", "Meus ingressos") : "") +
    (u && u.tipo === "organizador" ? link("painel.html", "Meus eventos") + link("validar.html", "Validar entrada") : "") +
    (u && u.tipo === "admin" ? link("admin.html", "Administração") : "");
  const conta = u
    ? `<a class="usuario${atual === "conta.html" ? " ativo" : ""}" href="conta.html" title="Minha conta">${avatarHtml(u)}<span class="nome">${esc(u.nome)}</span></a><button id="sair" class="sair" type="button">Sair</button>`
    : '<a class="entrar" href="login.html">Entrar</a>';
  document.getElementById("nav").innerHTML =
    `<div class="nav-links">${links}</div><div class="nav-conta">${conta}</div>`;
  const sair = document.getElementById("sair");
  if (sair) sair.onclick = () => Auth.sair();
  mostrarAvisoGuardado();
  if (u && !montarNav.conferido) { montarNav.conferido = true; conferirConta(); }
}

// Os dados da conta ficam guardados desde o login. Confere com a API em segundo plano:
// assim, por exemplo, um organizador recém-aprovado já vê o menu novo.
async function conferirConta() {
  try {
    const eu = await api("/auth/eu");
    if (JSON.stringify(eu) !== localStorage.getItem("usuario")) {
      localStorage.setItem("usuario", JSON.stringify(eu));
      montarNav();
    }
  } catch { /* sem conexão: segue com o que está guardado */ }
}

// Guarda um aviso para aparecer no canto da tela na PRÓXIMA página aberta
// (use logo antes de mudar de página). tipo: ok, info ou erro.
function avisar(texto, tipo = "ok") {
  sessionStorage.setItem("aviso", JSON.stringify({ texto, tipo }));
}
function mostrarAvisoGuardado() {
  const guardado = sessionStorage.getItem("aviso");
  if (!guardado || !document.body) return;
  sessionStorage.removeItem("aviso");
  const { texto, tipo } = JSON.parse(guardado);
  const el = document.createElement("div");
  el.className = "toast " + tipo;
  el.setAttribute("role", "status");
  el.innerHTML = `<span>${esc(texto)}</span><button type="button" aria-label="Fechar aviso">×</button>`;
  document.body.appendChild(el);
  const fechar = () => { el.classList.add("saindo"); setTimeout(() => el.remove(), 250); };
  el.querySelector("button").onclick = fechar;
  setTimeout(fechar, 7000);
}
