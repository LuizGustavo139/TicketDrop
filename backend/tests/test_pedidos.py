"""Compra de ingressos, incluindo duas pessoas tentando o último ingresso ao mesmo tempo."""
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from conftest import engine


def comprar(client, cab, *itens):
    corpo = {"itens": [{"tipo_ingresso_id": t, "quantidade": q} for t, q in itens]}
    return client.post("/pedidos", headers=cab, json=corpo)


def test_compra_calcula_total_e_gera_ingressos(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado(tipos=[("Pista", "50.00", 100), ("VIP", "120.50", 10)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    cliente, _ = novo_usuario("cliente")

    r = comprar(client, cliente, (pista, 2), (vip, 1))
    assert r.status_code == 201
    pedido = r.json()
    assert pedido["status"] == "pago"
    assert pedido["valor_total"] == "220.50"
    assert len(pedido["ingressos"]) == 3
    assert len({i["codigo_qr"] for i in pedido["ingressos"]}) == 3  # QR único

    tipos = {t["id"]: t for t in client.get(f"/eventos/{evento['id']}").json()["tipos_ingresso"]}
    assert tipos[pista]["quantidade_vendida"] == 2 and tipos[vip]["disponiveis"] == 9
    assert len(client.get("/ingressos/meus", headers=cliente).json()) == 3


def test_itens_repetidos_somam(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado()
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    assert comprar(client, cliente, (tipo, 6), (tipo, 5)).status_code == 422  # 11 > 10
    assert comprar(client, cliente, (tipo, 5), (tipo, 5)).status_code == 201


def test_mais_que_o_estoque(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado(tipos=[("Pista", "10.00", 3)])
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    r = comprar(client, cliente, (tipo, 4))
    assert r.status_code == 409 and "Restam apenas 3" in r.json()["detail"]
    comprar(client, cliente, (tipo, 3))
    r = comprar(client, cliente, (tipo, 1))
    assert r.status_code == 409 and "esgotado" in r.json()["detail"]


def test_compra_falha_inteira_se_um_item_falhar(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado(tipos=[("Pista", "10.00", 100), ("VIP", "50.00", 1)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    cliente, _ = novo_usuario("cliente")
    assert comprar(client, cliente, (pista, 2), (vip, 2)).status_code == 409
    tipos = client.get(f"/eventos/{evento['id']}").json()["tipos_ingresso"]
    assert all(t["quantidade_vendida"] == 0 for t in tipos)  # nada foi gravado


def test_nao_vende_evento_rascunho_cancelado_ou_passado(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado()
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")

    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "rascunho"})
    assert comprar(client, cliente, (tipo, 1)).status_code == 409

    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "publicado"})
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET data_hora = now() - interval '1 hour'"))
    r = comprar(client, cliente, (tipo, 1))
    assert r.status_code == 409 and "já aconteceu" in r.json()["detail"]

    # Cancelado é o último passo: depois dele o evento não volta mais
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    assert comprar(client, cliente, (tipo, 1)).status_code == 409


def test_tipo_inexistente(client, novo_usuario):
    cliente, _ = novo_usuario("cliente")
    assert comprar(client, cliente, (999, 1)).status_code == 404


def test_compra_exige_login(client, evento_publicado):
    _, evento = evento_publicado()
    r = client.post("/pedidos", json={"itens": [{"tipo_ingresso_id": evento["tipos_ingresso"][0]["id"], "quantidade": 1}]})
    assert r.status_code in (401, 403)


def test_compras_ao_mesmo_tempo_nao_passam_do_estoque(client, novo_usuario, evento_publicado):
    """12 compras simultâneas para 5 ingressos: exatamente 5 dão certo."""
    _, evento = evento_publicado(tipos=[("Últimos", "10.00", 5)])
    tipo = evento["tipos_ingresso"][0]["id"]
    compradores = [novo_usuario("cliente")[0] for _ in range(12)]

    with ThreadPoolExecutor(max_workers=12) as pool:
        respostas = list(pool.map(lambda cab: comprar(client, cab, (tipo, 1)).status_code, compradores))

    assert respostas.count(201) == 5
    assert respostas.count(409) == 7
    with engine.connect() as c:
        vendidos = c.execute(text("SELECT quantidade_vendida FROM tipos_ingresso WHERE id = :id"), {"id": tipo}).scalar_one()
        ingressos = c.execute(text("SELECT count(*) FROM ingressos")).scalar_one()
    assert vendidos == ingressos == 5
