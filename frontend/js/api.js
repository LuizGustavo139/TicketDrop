// Endereço da API. Se mudar a porta do uvicorn, altere aqui.
const API = "http://127.0.0.1:8000";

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
    throw new Error("Não foi possível falar com a API. O servidor está rodando?");
  }
  if (r.status === 204) return null;
  const dados = await r.json().catch(() => null);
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
      ? (u.tipo === "organizador" ? '<a href="painel.html">Meus eventos</a>' : "") +
        `<span>${esc(u.nome)}</span><button id="sair">Sair</button>`
      : '<a href="login.html">Entrar</a>');
  const sair = document.getElementById("sair");
  if (sair) sair.onclick = () => Auth.sair();
}
