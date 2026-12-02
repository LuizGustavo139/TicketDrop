// Endereço da API.
// No seu computador (Live Server) usa o servidor local; hospedado, usa a API da Render.
// Depois de criar a API na Render, troque o endereço de produção abaixo.
const API_PRODUCAO = "https://COLOQUE-AQUI-O-ENDERECO-DA-SUA-API.onrender.com";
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
    location.href = "index.html";
  },
};

async function api(caminho, { metodo = "GET", corpo } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (Auth.token) headers.Authorization = "Bearer " + Auth.token;
  let r;
  try {
    r = await fetch(API + caminho, { method: metodo, headers, body: corpo ? JSON.stringify(corpo) : undefined });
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
    throw new Error(msg);
  }
  return dados;
}

const brl = (v) => Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const dataBR = (iso) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "long", timeStyle: "short" });
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function montarNav() {
  const u = Auth.usuario;
  document.getElementById("nav").innerHTML =
    '<a href="index.html">Eventos</a>' +
    (u
      ? '<a href="meus-ingressos.html">Meus ingressos</a>' +
        (u.tipo === "organizador" ? '<a href="painel.html">Meus eventos</a><a href="validar.html">Validar entrada</a>' : "") +
        `<span>${esc(u.nome)}</span><button id="sair">Sair</button>`
      : '<a href="login.html">Entrar</a>');
  const sair = document.getElementById("sair");
  if (sair) sair.onclick = () => Auth.sair();
}
