"""Limite de tentativas de login e "esqueci minha senha"."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.routers import auth as rotas_auth
from conftest import SENHA, auth, cadastrar, engine

EMAIL = "ana@teste.com"


@pytest.fixture
def conta(client):
    cadastrar(client, "Ana", EMAIL)


@pytest.fixture
def links(monkeypatch):
    """Captura os tokens que seriam mostrados no terminal."""
    capturados = []
    monkeypatch.setattr(rotas_auth, "enviar_link_redefinicao", lambda email, nome, token: capturados.append(token))
    return capturados


def errar(client, email=EMAIL, vezes=1):
    for _ in range(vezes):
        r = client.post("/auth/login", json={"email": email, "senha": "senha-errada"})
        assert r.status_code == 401


# ------------------------------------------------------- limite de login
def test_bloqueia_depois_de_5_senhas_erradas(client, conta):
    errar(client, vezes=rotas_auth.MAX_FALHAS_POR_EMAIL)
    r = client.post("/auth/login", json={"email": EMAIL, "senha": SENHA})  # até a senha certa
    assert r.status_code == 429
    assert "minuto" in r.json()["detail"]
    assert int(r.headers["Retry-After"]) > 0


def test_bloqueio_vale_tambem_com_maiusculas(client, conta):
    errar(client, email="ANA@TESTE.COM", vezes=rotas_auth.MAX_FALHAS_POR_EMAIL)
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 429


def test_acertar_zera_o_contador(client, conta):
    errar(client, vezes=rotas_auth.MAX_FALHAS_POR_EMAIL - 1)
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 200
    errar(client, vezes=rotas_auth.MAX_FALHAS_POR_EMAIL - 1)
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 200


def test_falhas_antigas_nao_contam(client, conta):
    errar(client, vezes=rotas_auth.MAX_FALHAS_POR_EMAIL)
    with engine.begin() as c:  # "volta no tempo" as falhas
        c.execute(text("UPDATE falhas_login SET criado_em = criado_em - interval '16 minutes'"))
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 200


def test_bloqueia_por_ip_tentando_varios_emails(client, conta):
    # 20 e-mails diferentes, 1 erro cada: nenhum bate o limite por e-mail, mas o IP sim
    for i in range(rotas_auth.MAX_FALHAS_POR_IP):
        errar(client, email=f"tentativa{i}@teste.com")
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 429


# --------------------------------------------------- esqueci minha senha
def test_resposta_igual_para_email_existente_ou_nao(client, conta, links):
    existe = client.post("/auth/esqueci-senha", json={"email": EMAIL})
    nao_existe = client.post("/auth/esqueci-senha", json={"email": "ninguem@teste.com"})
    assert existe.status_code == nao_existe.status_code == 202
    assert existe.json() == nao_existe.json()
    assert len(links) == 1  # só gerou link para quem tem conta


def test_banco_guarda_so_o_hash_do_token(client, conta, links):
    client.post("/auth/esqueci-senha", json={"email": EMAIL})
    with engine.connect() as c:
        guardado = c.execute(text("SELECT token_hash FROM redefinicoes_senha")).scalar_one()
    assert links[0] not in guardado and len(guardado) == 64


def test_redefinir_senha_completo(client, conta, links):
    token_antigo = client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).json()["access_token"]
    client.post("/auth/esqueci-senha", json={"email": EMAIL})

    r = client.post("/auth/redefinir-senha", json={"token": links[0], "nova_senha": "senha-nova-456"})
    assert r.status_code == 204

    # Senha antiga não entra mais; a nova entra
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 401
    assert client.post("/auth/login", json={"email": EMAIL, "senha": "senha-nova-456"}).status_code == 200
    # O login feito antes da troca deixa de valer
    assert client.get("/auth/eu", headers=auth(token_antigo)).status_code == 401


def test_link_so_funciona_uma_vez(client, conta, links):
    client.post("/auth/esqueci-senha", json={"email": EMAIL})
    assert client.post("/auth/redefinir-senha", json={"token": links[0], "nova_senha": "senha-nova-456"}).status_code == 204
    r = client.post("/auth/redefinir-senha", json={"token": links[0], "nova_senha": "outra-senha-789"})
    assert r.status_code == 400


def test_usar_um_link_invalida_os_outros(client, conta, links):
    client.post("/auth/esqueci-senha", json={"email": EMAIL})
    client.post("/auth/esqueci-senha", json={"email": EMAIL})
    assert client.post("/auth/redefinir-senha", json={"token": links[1], "nova_senha": "senha-nova-456"}).status_code == 204
    assert client.post("/auth/redefinir-senha", json={"token": links[0], "nova_senha": "outra-senha-789"}).status_code == 400


def test_link_expirado(client, conta, links):
    client.post("/auth/esqueci-senha", json={"email": EMAIL})
    with engine.begin() as c:
        c.execute(text("UPDATE redefinicoes_senha SET expira_em = :quando"), {"quando": datetime.now(timezone.utc) - timedelta(seconds=1)})
    assert client.post("/auth/redefinir-senha", json={"token": links[0], "nova_senha": "senha-nova-456"}).status_code == 400


def test_token_inventado(client, conta):
    r = client.post("/auth/redefinir-senha", json={"token": "x" * 43, "nova_senha": "senha-nova-456"})
    assert r.status_code == 400


def test_no_maximo_3_links_por_hora(client, conta, links):
    for _ in range(rotas_auth.MAX_LINKS_POR_HORA + 2):
        assert client.post("/auth/esqueci-senha", json={"email": EMAIL}).status_code == 202
    assert len(links) == rotas_auth.MAX_LINKS_POR_HORA


def test_redefinir_libera_login_bloqueado(client, conta, links):
    errar(client, vezes=rotas_auth.MAX_FALHAS_POR_EMAIL)
    client.post("/auth/esqueci-senha", json={"email": EMAIL})
    client.post("/auth/redefinir-senha", json={"token": links[0], "nova_senha": "senha-nova-456"})
    assert client.post("/auth/login", json={"email": EMAIL, "senha": "senha-nova-456"}).status_code == 200
