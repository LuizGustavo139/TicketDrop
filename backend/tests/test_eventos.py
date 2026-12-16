from datetime import datetime, timedelta

from conftest import data_futura


def novo_evento(client, cab, **extra):
    corpo = {"titulo": "Show", "local": "Arena", "data_hora": data_futura(), **extra}
    return client.post("/eventos", headers=cab, json=corpo)


def test_cliente_nao_cria_evento(client, novo_usuario):
    cliente, _ = novo_usuario("cliente")
    assert novo_evento(client, cliente).status_code == 403


def test_evento_nasce_rascunho(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    r = novo_evento(client, org)
    assert r.status_code == 201 and r.json()["status"] == "rascunho"


def test_data_no_passado_e_recusada(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    ontem = (datetime.now() - timedelta(days=1)).isoformat()
    assert novo_evento(client, org, data_hora=ontem).status_code == 422


def test_rascunho_so_o_dono_ve(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    outro_org, _ = novo_usuario("organizador")
    evento_id = novo_evento(client, org).json()["id"]
    assert client.get(f"/eventos/{evento_id}", headers=org).status_code == 200
    assert client.get(f"/eventos/{evento_id}", headers=outro_org).status_code == 404
    assert client.get(f"/eventos/{evento_id}").status_code == 404
    assert client.get("/eventos").json() == []


def test_publicar_exige_tipo_de_ingresso(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento_id = novo_evento(client, org).json()["id"]
    assert client.patch(f"/eventos/{evento_id}", headers=org, json={"status": "publicado"}).status_code == 409


def test_evento_publicado_aparece_na_lista(client, evento_publicado):
    _, evento = evento_publicado()
    lista = client.get("/eventos").json()
    assert [e["id"] for e in lista] == [evento["id"]]
    assert client.get("/eventos?busca=show").json()[0]["id"] == evento["id"]
    assert client.get("/eventos?busca=inexistente").json() == []


def test_outro_organizador_nao_mexe(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado()
    intruso, _ = novo_usuario("organizador")
    assert client.patch(f"/eventos/{evento['id']}", headers=intruso, json={"titulo": "Hackeado"}).status_code == 403
    assert client.delete(f"/eventos/{evento['id']}", headers=intruso).status_code == 403
    r = client.post(f"/eventos/{evento['id']}/tipos-ingresso", headers=intruso, json={"nome": "X", "preco": "1.00", "quantidade_total": 1})
    assert r.status_code == 403


def test_nao_apaga_evento_com_venda(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado()
    cliente, _ = novo_usuario("cliente")
    tipo_id = evento["tipos_ingresso"][0]["id"]
    client.post("/pedidos", headers=cliente, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": 1}]})
    assert client.delete(f"/eventos/{evento['id']}", headers=org).status_code == 409
    assert client.delete(f"/eventos/{evento['id']}/tipos-ingresso/{tipo_id}", headers=org).status_code == 409


def test_quantidade_nao_fica_abaixo_do_vendido(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado()
    cliente, _ = novo_usuario("cliente")
    tipo_id = evento["tipos_ingresso"][0]["id"]
    client.post("/pedidos", headers=cliente, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": 3}]})
    r = client.patch(f"/eventos/{evento['id']}/tipos-ingresso/{tipo_id}", headers=org, json={"quantidade_total": 2})
    assert r.status_code == 409


def test_publicado_precisa_de_um_tipo(client, evento_publicado):
    org, evento = evento_publicado()
    tipo_id = evento["tipos_ingresso"][0]["id"]
    assert client.delete(f"/eventos/{evento['id']}/tipos-ingresso/{tipo_id}", headers=org).status_code == 409


def test_apagar_evento_sem_venda(client, evento_publicado):
    org, evento = evento_publicado()
    assert client.delete(f"/eventos/{evento['id']}", headers=org).status_code == 204
    assert client.get(f"/eventos/{evento['id']}").status_code == 404
