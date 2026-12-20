"""Imagem de capa dos eventos."""
from sqlalchemy import text

from app.routers import eventos as rotas_eventos
from conftest import data_futura, engine

PNG = bytes.fromhex("89504e470d0a1a0a") + b"conteudo-de-teste-png"
JPEG = bytes.fromhex("ffd8ffe0") + b"conteudo-de-teste-jpeg"
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"conteudo"


def enviar(client, cab, evento_id, dados, tipo="image/png"):
    return client.put(f"/eventos/{evento_id}/capa", headers={**cab, "Content-Type": tipo}, content=dados)


def test_enviar_ver_e_trocar_capa(client, evento_publicado):
    org, evento = evento_publicado()
    assert evento["capa_url"] is None

    r = enviar(client, org, evento["id"], PNG)
    assert r.status_code == 200
    url = r.json()["capa_url"]
    assert url.startswith(f"/eventos/{evento['id']}/capa?v=")

    imagem = client.get(url)
    assert imagem.status_code == 200 and imagem.content == PNG
    assert imagem.headers["content-type"] == "image/png"
    assert "immutable" in imagem.headers["cache-control"]

    # A capa aparece na lista pública e no detalhe
    assert client.get("/eventos").json()[0]["capa_url"] == url
    assert client.get(f"/eventos/{evento['id']}").json()["capa_url"] == url

    # Trocar: o formato é detectado pelo conteúdo, e o endereço muda
    # (mesmo trocando logo em seguida, o ?v= muda: ele usa milissegundos)
    r = enviar(client, org, evento["id"], JPEG, tipo="image/jpeg")
    assert r.json()["capa_url"] != url
    assert client.get(r.json()["capa_url"]).headers["content-type"] == "image/jpeg"


def test_webp_aceito(client, evento_publicado):
    org, evento = evento_publicado()
    r = enviar(client, org, evento["id"], WEBP, tipo="image/webp")
    assert r.status_code == 200
    assert client.get(r.json()["capa_url"]).headers["content-type"] == "image/webp"


def test_capa_em_rascunho(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento = client.post("/eventos", headers=org, json={"titulo": "Rascunho", "local": "Arena", "data_hora": data_futura()}).json()
    assert enviar(client, org, evento["id"], PNG).status_code == 200


def test_formato_errado_e_recusado(client, evento_publicado):
    org, evento = evento_publicado()
    # Diz que é PNG, mas é texto: o conteúdo é que manda
    r = enviar(client, org, evento["id"], b"<script>alert(1)</script>", tipo="image/png")
    assert r.status_code == 415
    assert enviar(client, org, evento["id"], b"", tipo="image/png").status_code == 422


def test_imagem_grande_demais(client, evento_publicado, monkeypatch):
    monkeypatch.setattr(rotas_eventos, "TAMANHO_MAX_CAPA", 50)
    org, evento = evento_publicado()
    r = enviar(client, org, evento["id"], PNG + b"x" * 100)
    assert r.status_code == 413


def test_so_o_dono_altera_a_capa(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado()
    intruso, _ = novo_usuario("organizador")
    cliente, _ = novo_usuario("cliente")
    assert enviar(client, intruso, evento["id"], PNG).status_code == 403
    assert enviar(client, cliente, evento["id"], PNG).status_code == 403
    assert client.put(f"/eventos/{evento['id']}/capa", content=PNG, headers={"Content-Type": "image/png"}).status_code in (401, 403)
    assert client.delete(f"/eventos/{evento['id']}/capa", headers=intruso).status_code == 403


def test_evento_cancelado_nao_altera_capa(client, evento_publicado):
    org, evento = evento_publicado()
    enviar(client, org, evento["id"], PNG)
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    assert enviar(client, org, evento["id"], JPEG, tipo="image/jpeg").status_code == 409
    assert client.delete(f"/eventos/{evento['id']}/capa", headers=org).status_code == 409


def test_remover_capa(client, evento_publicado):
    org, evento = evento_publicado()
    url = enviar(client, org, evento["id"], PNG).json()["capa_url"]
    r = client.delete(f"/eventos/{evento['id']}/capa", headers=org)
    assert r.status_code == 200 and r.json()["capa_url"] is None
    assert client.get(url).status_code == 404


def test_evento_sem_capa(client, evento_publicado):
    _, evento = evento_publicado()
    assert client.get(f"/eventos/{evento['id']}/capa").status_code == 404


def test_apagar_evento_apaga_a_capa(client, evento_publicado):
    org, evento = evento_publicado()
    enviar(client, org, evento["id"], PNG)
    assert client.delete(f"/eventos/{evento['id']}", headers=org).status_code == 204
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM capas_evento")).scalar_one() == 0
