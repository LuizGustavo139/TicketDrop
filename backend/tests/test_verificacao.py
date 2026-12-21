"""Código de verificação do e-mail no cadastro."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app import email as correio
from app.routers import auth as rotas_auth
from conftest import CODIGOS, SENHA, cadastrar, engine

EMAIL = "nova@teste.com"


def pedir(client, email=EMAIL):
    return client.post("/auth/cadastro/codigo", json={"email": email})


def criar(client, codigo, email=EMAIL):
    return client.post("/auth/cadastro", json={"nome": "Nova", "email": email, "senha": SENHA, "codigo": codigo, "aceito_termos": True})


def codigo_errado(certo: str) -> str:
    return f"{(int(certo) + 1) % 1_000_000:06d}"


def voltar_no_tempo(segundos: int):
    with engine.begin() as c:
        c.execute(text("UPDATE verificacoes_email SET criado_em = criado_em - make_interval(secs => :s)"), {"s": segundos})


def test_fluxo_completo(client):
    r = pedir(client)
    assert r.status_code == 202
    corpo = r.json()
    assert corpo["expira_em_minutos"] == 10 and corpo["reenviar_em_segundos"] == 60
    assert corpo["enviado_por"] == "terminal"  # testes rodam sem SMTP
    assert len(CODIGOS[EMAIL]) == 6 and CODIGOS[EMAIL].isdigit()
    assert criar(client, CODIGOS[EMAIL]).status_code == 201
    assert client.post("/auth/login", json={"email": EMAIL, "senha": SENHA}).status_code == 200


def test_sem_codigo_nao_cria_conta(client):
    r = client.post("/auth/cadastro", json={"nome": "Nova", "email": EMAIL, "senha": SENHA})
    assert r.status_code == 422
    assert criar(client, "12345").status_code == 422  # precisa ter 6 dígitos


def test_codigo_nunca_pedido(client):
    r = criar(client, "123456")
    assert r.status_code == 400 and "Peça um novo código" in r.json()["detail"]


def test_codigo_errado_conta_tentativas(client):
    pedir(client)
    r = criar(client, codigo_errado(CODIGOS[EMAIL]))
    assert r.status_code == 400 and "4 tentativa" in r.json()["detail"]
    assert criar(client, CODIGOS[EMAIL]).status_code == 201  # ainda dá para acertar


def test_bloqueia_depois_de_5_erros(client):
    pedir(client)
    certo = CODIGOS[EMAIL]
    for _ in range(rotas_auth.MAX_TENTATIVAS_CODIGO):
        assert criar(client, codigo_errado(certo)).status_code == 400
    r = criar(client, certo)  # nem o certo passa mais
    assert r.status_code == 400 and "novo código" in r.json()["detail"]


def test_codigo_expirado(client):
    pedir(client)
    with engine.begin() as c:
        c.execute(text("UPDATE verificacoes_email SET expira_em = :q"), {"q": datetime.now(timezone.utc) - timedelta(seconds=1)})
    assert criar(client, CODIGOS[EMAIL]).status_code == 400


def test_codigo_de_outro_email_nao_serve(client):
    pedir(client, "outra@teste.com")
    pedir(client)
    codigo_da_outra = CODIGOS["outra@teste.com"]
    if codigo_da_outra != CODIGOS[EMAIL]:
        assert criar(client, codigo_da_outra).status_code == 400


def test_espera_60s_para_reenviar(client):
    pedir(client)
    r = pedir(client)
    assert r.status_code == 429 and "segundo" in r.json()["detail"]
    assert 0 < int(r.headers["Retry-After"]) <= 60


def test_novo_codigo_invalida_o_anterior(client):
    pedir(client)
    primeiro = CODIGOS[EMAIL]
    voltar_no_tempo(61)
    assert pedir(client).status_code == 202
    segundo = CODIGOS[EMAIL]
    if primeiro != segundo:
        assert criar(client, primeiro).status_code == 400
    assert criar(client, segundo).status_code == 201


def test_no_maximo_5_codigos_por_hora(client):
    for _ in range(rotas_auth.MAX_CODIGOS_POR_HORA):
        assert pedir(client).status_code == 202
        voltar_no_tempo(61)
    r = pedir(client)
    assert r.status_code == 429 and "mais tarde" in r.json()["detail"]


def test_email_ja_cadastrado_nem_recebe_codigo(client):
    cadastrar(client, "Ana", EMAIL)
    CODIGOS.clear()
    assert pedir(client, EMAIL.upper()).status_code == 409
    assert CODIGOS == {}


def test_banco_guarda_so_o_hash(client):
    pedir(client)
    with engine.connect() as c:
        guardado = c.execute(text("SELECT codigo_hash FROM verificacoes_email")).scalar_one()
    assert CODIGOS[EMAIL] not in guardado and len(guardado) == 64


def test_codigo_usado_nao_serve_de_novo(client):
    pedir(client)
    criar(client, CODIGOS[EMAIL])
    with engine.begin() as c:  # apaga a conta, mas o código continua marcado como usado
        c.execute(text("DELETE FROM usuarios"))
    assert criar(client, CODIGOS[EMAIL]).status_code == 400


def test_falha_no_envio_nao_guarda_codigo(client, monkeypatch):
    def falhar(email, codigo):
        raise correio.FalhaEnvio("servidor fora do ar")

    monkeypatch.setattr(rotas_auth, "enviar_codigo_verificacao", falhar)
    r = pedir(client)
    assert r.status_code == 502
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM verificacoes_email")).scalar_one() == 0


@pytest.mark.parametrize("email", ["ana@teste", "sem-arroba", ""])
def test_email_invalido(client, email):
    assert pedir(client, email).status_code == 422
