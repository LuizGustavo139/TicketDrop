"""Pedido para ser organizador e aprovação pelo admin."""
from conftest import cadastrar, data_futura, entrar

EVENTO = {"titulo": "Meu Show", "local": "Arena", "data_hora": None}


def pedir_organizador(client, email="org@teste.com"):
    r = cadastrar(client, "Org", email, tipo="organizador")
    assert r.status_code == 201
    return r.json()


def test_quem_pede_organizador_fica_pendente_como_cliente(client):
    dados = pedir_organizador(client)
    assert dados["tipo"] == "cliente"
    assert dados["organizador_status"] == "pendente"


def test_pendente_nao_cria_evento(client):
    pedir_organizador(client)
    cab = entrar(client, "org@teste.com")
    r = client.post("/eventos", headers=cab, json={**EVENTO, "data_hora": data_futura()})
    assert r.status_code == 403


def test_admin_aprova_e_organizador_passa_a_criar_eventos(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    pedido = pedir_organizador(client)

    pendentes = client.get("/admin/organizadores", headers=admin)
    assert pendentes.status_code == 200
    assert [u["id"] for u in pendentes.json()] == [pedido["id"]]

    r = client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=admin)
    assert r.status_code == 200
    assert r.json()["tipo"] == "organizador" and r.json()["organizador_status"] == "aprovado"
    assert client.get("/admin/organizadores", headers=admin).json() == []

    cab = entrar(client, "org@teste.com")
    assert client.post("/eventos", headers=cab, json={**EVENTO, "data_hora": data_futura()}).status_code == 201


def test_aprovar_duas_vezes(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    pedido = pedir_organizador(client)
    client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=admin)
    assert client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=admin).status_code == 409


def test_recusar_mantem_cliente(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    pedido = pedir_organizador(client)
    r = client.post(f"/admin/organizadores/{pedido['id']}/recusar", headers=admin)
    assert r.status_code == 200
    assert r.json()["tipo"] == "cliente" and r.json()["organizador_status"] == "recusado"
    recusados = client.get("/admin/organizadores?status=recusado", headers=admin).json()
    assert [u["id"] for u in recusados] == [pedido["id"]]
    # Recusado ainda pode ser aprovado depois
    assert client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=admin).status_code == 200


def test_so_recusa_pendente(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    pedido = pedir_organizador(client)
    client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=admin)
    assert client.post(f"/admin/organizadores/{pedido['id']}/recusar", headers=admin).status_code == 409


def test_usuario_sem_pedido_nao_e_encontrado(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    _, cliente = novo_usuario("cliente")
    assert client.post(f"/admin/organizadores/{cliente['id']}/aprovar", headers=admin).status_code == 404


def test_rotas_de_admin_bloqueadas_para_outros(client, novo_usuario):
    pedido = pedir_organizador(client)
    for tipo in ("cliente", "organizador"):
        cab, _ = novo_usuario(tipo)
        assert client.get("/admin/organizadores", headers=cab).status_code == 403
        assert client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=cab).status_code == 403
    assert client.get("/admin/organizadores").status_code in (401, 403)
