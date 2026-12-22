"""Preparação dos testes.

Os testes usam um banco PostgreSQL LOCAL separado, configurado em backend/.env.test
(veja .env.test.example). Nunca o banco do .env, que pode ser o de produção.
No começo da sessão o banco de teste é zerado e recriado pelas migrações do Alembic
(isso também testa as migrações); antes de cada teste, as tabelas são esvaziadas.
"""
import itertools
import os
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest

BACKEND = Path(__file__).resolve().parent.parent


def _configurar_banco_de_teste() -> None:
    arquivo = BACKEND / ".env.test"
    valores = {}
    if os.environ.get("TEST_DATABASE_URL"):  # ex.: em CI, sem arquivo
        valores["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    elif not arquivo.exists():
        pytest.exit(
            "Falta o arquivo backend/.env.test. Copie o .env.test.example, "
            "ponha a senha do PostgreSQL local e crie o banco sistema_ingresso_teste.",
            returncode=4,
        )
    else:
        valores = _ler_arquivo(arquivo)
    _validar_e_aplicar(valores)


def _ler_arquivo(arquivo: Path) -> dict:
    valores = {}
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            chave, valor = linha.split("=", 1)
            valores[chave.strip()] = valor.strip()
    return valores


def _validar_e_aplicar(valores: dict) -> None:
    url = valores.get("DATABASE_URL", "")
    partes = urlsplit(url)
    nome_banco = partes.path.lstrip("/")
    if partes.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in nome_banco:
        pytest.exit(
            f"Por segurança, os testes só rodam num banco LOCAL com 'test' no nome "
            f"(recebido: {partes.hostname}/{nome_banco}). Eles apagam todas as tabelas.",
            returncode=4,
        )

    # Variáveis de ambiente têm prioridade sobre o .env (que pode ser o de produção)
    os.environ["DATABASE_URL"] = url
    os.environ["SECRET_KEY"] = valores.get("SECRET_KEY", "chave-so-para-testes-" + "x" * 32)
    os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"
    os.environ["FRONTEND_URL"] = "http://teste.local"
    # Os testes nunca enviam e-mail de verdade, mesmo que o .env tenha SMTP/Brevo
    os.environ["SMTP_HOST"] = ""
    os.environ["BREVO_API_KEY"] = ""
    os.environ["EMAIL_RESPOSTAS"] = ""


# Precisa rodar ANTES de importar qualquer coisa de app/
_configurar_banco_de_teste()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.routers.auth import enviar_codigo_verificacao as ENVIAR_CODIGO_REAL  # noqa: E402
from app.routers.pedidos import enviar_ingressos as ENVIAR_INGRESSOS_REAL  # noqa: E402

TABELAS = [
    "seguidores", "avaliacoes", "lista_espera", "transferencias", "ingressos", "pedidos", "cupons", "tipos_ingresso", "eventos",
    "redefinicoes_senha", "falhas_login", "verificacoes_email", "usuarios",
]
SENHA = "senha-de-teste-123"

# Códigos de verificação "enviados" durante o teste: {email: último código}
CODIGOS: dict[str, str] = {}
# E-mails de compra "enviados" durante o teste: [(email, nome, resumo)]
EMAILS_COMPRA: list = []


@pytest.fixture(scope="session", autouse=True)
def banco():
    """Zera o banco de teste e aplica todas as migrações."""
    with engine.begin() as conexao:
        conexao.execute(text("DROP SCHEMA public CASCADE"))
        conexao.execute(text("CREATE SCHEMA public"))
    config = Config(str(BACKEND / "alembic.ini"))
    with engine.begin() as conexao:
        config.attributes["connection"] = conexao
        command.upgrade(config, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def tabelas_vazias(banco):
    with engine.begin() as conexao:
        conexao.execute(text(f"TRUNCATE {', '.join(TABELAS)} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def capturar_codigos(monkeypatch):
    """Em vez de enviar e-mail, guarda o código em CODIGOS."""
    from app.routers import auth as rotas_auth

    CODIGOS.clear()
    monkeypatch.setattr(rotas_auth, "enviar_codigo_verificacao", lambda email, codigo: CODIGOS.__setitem__(email, codigo))


@pytest.fixture(autouse=True)
def capturar_emails_de_compra(monkeypatch):
    """Em vez de enviar o e-mail da compra, guarda em EMAILS_COMPRA."""
    from app.routers import pedidos as rotas_pedidos

    EMAILS_COMPRA.clear()
    monkeypatch.setattr(rotas_pedidos, "enviar_ingressos", lambda *args: EMAILS_COMPRA.append(args))


class ClienteDeTeste(TestClient):
    """Nas compras sem nenhum `convidados`, preenche nomes sozinho.

    Assim os testes que só querem comprar vários ingressos não precisam inventar nomes.
    Quem quer testar a regra dos nomes manda `convidados` (mesmo vazio) em algum item.
    """

    def post(self, url, *args, json=None, **kwargs):
        if url == "/pedidos" and isinstance(json, dict) and isinstance(json.get("itens"), list):
            itens = json["itens"]
            if itens and all(isinstance(i, dict) and "convidados" not in i for i in itens):
                n = itertools.count(1)
                json = {**json, "itens": [
                    {**item, "convidados": [f"Convidado {next(n)}" for _ in range(item.get("quantidade", 1) - (pos == 0))]}
                    for pos, item in enumerate(itens)
                ]}
        return super().post(url, *args, json=json, **kwargs)


@pytest.fixture
def client():
    with ClienteDeTeste(app) as c:
        yield c


@pytest.fixture
def db():
    sessao = SessionLocal()
    yield sessao
    sessao.close()


# ------------------------------------------------------------------ ajudantes
_contador = itertools.count(1)


def data_futura(dias: int = 30) -> str:
    return (datetime.now() + timedelta(days=dias)).replace(microsecond=0).isoformat()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def cadastrar(client, nome: str, email: str, senha: str = SENHA, tipo: str = "cliente"):
    """Cadastro completo: pede o código para o e-mail e cria a conta com ele."""
    pedido = client.post("/auth/cadastro/codigo", json={"email": email})
    if pedido.status_code != 202:
        return pedido  # ex.: 409 e-mail já cadastrado
    codigo = CODIGOS[email.lower()]
    return client.post(
        "/auth/cadastro",
        json={"nome": nome, "email": email, "senha": senha, "tipo": tipo, "codigo": codigo, "aceito_termos": True},
    )


def entrar(client, email: str, senha: str = SENHA) -> dict:
    r = client.post("/auth/login", json={"email": email, "senha": senha})
    assert r.status_code == 200, r.text
    return auth(r.json()["access_token"])


@pytest.fixture
def novo_usuario(client):
    """Cria uma conta e devolve (cabeçalho de login, dados). tipo: cliente, organizador ou admin."""

    def criar(tipo: str = "cliente", nome: str = "Pessoa Teste"):
        n = next(_contador)
        email = f"pessoa{n}@teste.com"
        r = cadastrar(client, nome, email, tipo="organizador" if tipo == "organizador" else "cliente")
        assert r.status_code == 201, r.text
        if tipo in ("organizador", "admin"):
            # Aprovação direto no banco, para não depender da rota de admin
            with engine.begin() as conexao:
                conexao.execute(
                    text("UPDATE usuarios SET tipo = :tipo, organizador_status = :st WHERE email = :email"),
                    {"tipo": tipo, "st": "aprovado" if tipo == "organizador" else None, "email": email},
                )
        return entrar(client, email), r.json()

    return criar


@pytest.fixture
def evento_publicado(client, novo_usuario):
    """Cria um organizador com um evento publicado. Devolve (cabeçalho do organizador, evento)."""

    def criar(tipos=(("Pista", "50.00", 100),), cabecalho=None):
        org = cabecalho or novo_usuario("organizador")[0]
        r = client.post("/eventos", headers=org, json={"titulo": "Show de Teste", "local": "Arena", "data_hora": data_futura()})
        assert r.status_code == 201, r.text
        evento_id = r.json()["id"]
        for nome, preco, qtd in tipos:
            r = client.post(f"/eventos/{evento_id}/tipos-ingresso", headers=org, json={"nome": nome, "preco": preco, "quantidade_total": qtd})
            assert r.status_code == 201, r.text
        r = client.patch(f"/eventos/{evento_id}", headers=org, json={"status": "publicado"})
        assert r.status_code == 200, r.text
        return org, r.json()

    return criar
