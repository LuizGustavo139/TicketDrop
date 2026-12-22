"""Cadastro de organizador (sem aprovação), virar organizador e página pública."""
from sqlalchemy import text

from conftest import cadastrar, data_futura, engine, entrar

EVENTO = {"titulo": "Meu Show", "local": "Arena", "data_hora": None}


def criar_evento(client, cab, **extra):
    return client.post("/eventos", headers=cab, json={**EVENTO, "data_hora": data_futura(), **extra})


# ------------------------------------------------------------ cadastro direto
def test_cadastro_como_organizador_ja_cria_eventos(client):
    r = cadastrar(client, "Org", "org@teste.com", tipo="organizador")
    assert r.status_code == 201
    assert (r.json()["tipo"], r.json()["organizador_status"]) == ("organizador", "aprovado")
    assert criar_evento(client, entrar(client, "org@teste.com")).status_code == 201


def test_cliente_vira_organizador_pela_conta(client, novo_usuario):
    cab, _ = novo_usuario("cliente")
    assert criar_evento(client, cab).status_code == 403
    r = client.post("/auth/eu/organizador", headers=cab)
    assert r.status_code == 200 and r.json()["tipo"] == "organizador"
    assert criar_evento(client, cab).status_code == 201
    assert client.post("/auth/eu/organizador", headers=cab).status_code == 409  # já é


def test_admin_nao_vira_organizador(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    assert client.post("/auth/eu/organizador", headers=admin).status_code == 409
    assert client.post("/auth/eu/organizador").status_code == 401


# ---------------------------------------------- pedidos antigos (antes da mudança)
def _pedido_antigo(client, email="antigo@teste.com"):
    """Conta criada quando ainda havia aprovação: cliente com pedido pendente."""
    dados = cadastrar(client, "Antigo", email).json()
    with engine.begin() as c:
        c.execute(text("UPDATE usuarios SET organizador_status = 'pendente' WHERE id = :id"), {"id": dados["id"]})
    return dados


def test_admin_ainda_aprova_ou_recusa_pedidos_antigos(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    a, b = _pedido_antigo(client), _pedido_antigo(client, "outro@teste.com")
    assert sorted(u["id"] for u in client.get("/admin/organizadores", headers=admin).json()) == sorted([a["id"], b["id"]])
    assert client.post(f"/admin/organizadores/{a['id']}/aprovar", headers=admin).json()["tipo"] == "organizador"
    assert client.post(f"/admin/organizadores/{a['id']}/aprovar", headers=admin).status_code == 409
    assert client.post(f"/admin/organizadores/{b['id']}/recusar", headers=admin).json()["organizador_status"] == "recusado"
    assert client.post(f"/admin/organizadores/{b['id']}/recusar", headers=admin).status_code == 409


def test_rotas_de_admin_bloqueadas_para_outros(client, novo_usuario):
    pedido = _pedido_antigo(client)
    for tipo in ("cliente", "organizador"):
        cab, _ = novo_usuario(tipo)
        assert client.get("/admin/organizadores", headers=cab).status_code == 403
        assert client.post(f"/admin/organizadores/{pedido['id']}/aprovar", headers=cab).status_code == 403
    assert client.get("/admin/organizadores").status_code in (401, 403)


# ------------------------------------------------------------- página pública
def test_pagina_publica_do_organizador(client, novo_usuario, evento_publicado):
    org, dados = novo_usuario("organizador", nome="Olga Eventos")
    _, futuro = evento_publicado(cabecalho=org)
    criar_evento(client, org, titulo="Rascunho secreto")  # rascunho não aparece
    _, passado = evento_publicado(cabecalho=org)
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET data_hora = now() - interval '2 days' WHERE id = :id"), {"id": passado["id"]})

    r = client.get(f"/organizadores/{dados['id']}")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["nome"] == "Olga Eventos" and "email" not in corpo
    assert [e["id"] for e in corpo["eventos"]] == [futuro["id"]]
    assert corpo["eventos_realizados"] == 1
    assert corpo["eventos"][0]["organizador_nome"] == "Olga Eventos"


def test_evento_mostra_o_nome_do_organizador(client, novo_usuario, evento_publicado):
    org, dados = novo_usuario("organizador", nome="Olga Eventos")
    _, evento = evento_publicado(cabecalho=org)
    assert client.get(f"/eventos/{evento['id']}").json()["organizador_nome"] == "Olga Eventos"
    assert client.get("/eventos").json()[0]["organizador_nome"] == "Olga Eventos"


def test_pagina_de_quem_nao_e_organizador_ou_esta_desativado(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    _, cliente = novo_usuario("cliente")
    _, org = novo_usuario("organizador")
    assert client.get(f"/organizadores/{cliente['id']}").status_code == 404
    assert client.get("/organizadores/99999").status_code == 404
    client.post(f"/admin/usuarios/{org['id']}/desativar", headers=admin)
    assert client.get(f"/organizadores/{org['id']}").status_code == 404
