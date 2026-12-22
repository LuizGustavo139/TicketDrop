"""Foto de perfil."""
import uuid

from sqlalchemy import text

from app.routers import auth as rotas_auth
from conftest import SENHA, engine

PNG = bytes.fromhex("89504e470d0a1a0a") + b"conteudo-de-teste-png"
JPEG = bytes.fromhex("ffd8ffe0") + b"conteudo-de-teste-jpeg"


def enviar(client, cab, dados, tipo="image/png"):
    return client.put("/auth/eu/foto", headers={**cab, "Content-Type": tipo}, content=dados)


def total_de_fotos():
    with engine.connect() as c:
        return c.execute(text("SELECT count(*) FROM fotos_usuario")).scalar_one()


def test_enviar_ver_e_trocar_foto(client, novo_usuario):
    cab, _ = novo_usuario()
    assert client.get("/auth/eu", headers=cab).json()["foto_url"] is None

    r = enviar(client, cab, PNG)
    assert r.status_code == 200, r.text
    url = r.json()["foto_url"]
    assert client.get("/auth/eu", headers=cab).json()["foto_url"] == url
    imagem = client.get(url)
    assert imagem.status_code == 200 and imagem.content == PNG
    assert imagem.headers["content-type"] == "image/png"
    assert "private" in imagem.headers["cache-control"]

    # Trocar muda o endereço, e o antigo deixa de funcionar
    nova = enviar(client, cab, JPEG, tipo="image/jpeg").json()["foto_url"]
    assert nova != url
    assert client.get(nova).headers["content-type"] == "image/jpeg"
    assert client.get(url).status_code == 404
    assert total_de_fotos() == 1


def test_trocar_o_nome_mantem_a_foto(client, novo_usuario):
    cab, _ = novo_usuario()
    url = enviar(client, cab, PNG).json()["foto_url"]
    r = client.patch("/auth/eu", headers=cab, json={"nome": "Outro Nome"})
    assert r.json()["foto_url"] == url


def test_cada_conta_tem_a_sua_foto(client, novo_usuario):
    ana, _ = novo_usuario()
    bia, _ = novo_usuario()
    url_ana = enviar(client, ana, PNG).json()["foto_url"]
    url_bia = enviar(client, bia, JPEG).json()["foto_url"]
    client.delete("/auth/eu/foto", headers=bia)
    assert client.get(url_bia).status_code == 404
    assert client.get(url_ana).content == PNG


def test_remover_foto(client, novo_usuario):
    cab, _ = novo_usuario()
    url = enviar(client, cab, PNG).json()["foto_url"]
    r = client.delete("/auth/eu/foto", headers=cab)
    assert r.status_code == 200 and r.json()["foto_url"] is None
    assert client.get(url).status_code == 404
    assert client.delete("/auth/eu/foto", headers=cab).status_code == 200  # sem foto: nada a fazer


def test_foto_invalida(client, novo_usuario, monkeypatch):
    cab, _ = novo_usuario()
    assert enviar(client, cab, b"<script>alert(1)</script>").status_code == 415
    assert enviar(client, cab, b"").status_code == 422
    monkeypatch.setattr(rotas_auth, "TAMANHO_MAX_FOTO", 50)
    assert enviar(client, cab, PNG + b"x" * 100).status_code == 413
    assert total_de_fotos() == 0


def test_organizador_aparece_na_pagina_do_evento(client, evento_publicado):
    org, evento = evento_publicado()
    url = enviar(client, org, PNG).json()["foto_url"]
    publico = client.get(f"/eventos/{evento['id']}").json()["organizador"]
    assert publico == {"nome": "Pessoa Teste", "foto_url": url}  # sem e-mail
    pagina = client.get(f"/organizadores/{evento['organizador_id']}").json()
    assert pagina["foto_url"] == url


def test_foto_aparece_para_o_organizador_menos_nos_convidados(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado()
    ana, _ = novo_usuario(nome="Ana")
    url = enviar(client, ana, PNG).json()["foto_url"]
    r = client.post("/pedidos", headers=ana, json={"itens": [
        {"tipo_ingresso_id": evento["tipos_ingresso"][0]["id"], "quantidade": 2, "convidados": ["Beto Lima"]}
    ]})
    esperado = {None: url, "Beto Lima": None}

    lista = client.get(f"/relatorios/eventos/{evento['id']}/compradores", headers=org).json()
    assert {c["convidado"]: c["foto_url"] for c in lista} == esperado

    for ingresso in r.json()["ingressos"]:
        v = client.post("/ingressos/validar", headers=org, json={"codigo_qr": ingresso["codigo_qr"]}).json()
        assert v["foto_url"] == esperado[v["convidado"]]
    ultimas = client.get(f"/relatorios/eventos/{evento['id']}/placar", headers=org).json()["ultimas"]
    assert {u["nome"]: u["foto_url"] for u in ultimas} == {"Ana": url, "Beto Lima": None}


def test_admin_ve_a_foto_e_desativar_a_conta_esconde(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    cab, dados = novo_usuario()
    url = enviar(client, cab, PNG).json()["foto_url"]
    contas = client.get("/admin/usuarios", headers=admin).json()
    assert next(c for c in contas if c["id"] == dados["id"])["foto_url"] == url
    assert client.post(f"/admin/usuarios/{dados['id']}/desativar", headers=admin).status_code == 200
    assert client.get(url).status_code == 404


def test_foto_exige_login(client):
    assert enviar(client, {}, PNG).status_code in (401, 403)
    assert client.delete("/auth/eu/foto").status_code in (401, 403)
    assert client.get(f"/auth/fotos/{uuid.uuid4()}").status_code == 404


def test_excluir_a_conta_apaga_a_foto(client, novo_usuario):
    cab, _ = novo_usuario()
    url = enviar(client, cab, PNG).json()["foto_url"]
    assert client.request("DELETE", "/auth/eu", headers=cab, json={"senha": SENHA}).status_code == 204
    assert client.get(url).status_code == 404
    assert total_de_fotos() == 0
