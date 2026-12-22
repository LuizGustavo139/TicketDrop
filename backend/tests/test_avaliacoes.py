"""Avaliação dos eventos por quem entrou."""
import pytest

from conftest import SENHA


@pytest.fixture
def cenario(client, evento_publicado, novo_usuario):
    """Ana entrou no evento (ingresso validado); Bia comprou mas não entrou."""
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 10)])
    tipo = evento["tipos_ingresso"][0]["id"]
    ana, dados_ana = novo_usuario("cliente", nome="Ana Souza")
    bia, _ = novo_usuario("cliente", nome="Bia Lima")
    ingressos = {}
    for nome, cab in (("ana", ana), ("bia", bia)):
        r = client.post("/pedidos", headers=cab, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 1}]})
        ingressos[nome] = r.json()["ingressos"][0]
    r = client.post("/ingressos/validar", headers=org, json={"codigo_qr": ingressos["ana"]["codigo_qr"]})
    assert r.status_code == 200
    return org, evento["id"], ana, bia, dados_ana


def url(evento_id, minha=False):
    return f"/eventos/{evento_id}/avaliacoes" + ("/minha" if minha else "")


def test_so_quem_entrou_avalia(client, cenario, novo_usuario):
    _, evento, ana, bia, _ = cenario
    assert client.get(url(evento), headers=ana).json()["pode_avaliar"] is True
    assert client.get(url(evento), headers=bia).json()["pode_avaliar"] is False
    assert client.get(url(evento)).json()["pode_avaliar"] is False
    r = client.put(url(evento, True), headers=bia, json={"nota": 5})
    assert r.status_code == 403 and "entrou" in r.json()["detail"]
    assert client.put(url(evento, True), json={"nota": 5}).status_code == 401


def test_avaliar_editar_e_apagar(client, cenario):
    _, evento, ana, *_ = cenario
    r = client.put(url(evento, True), headers=ana, json={"nota": 4, "comentario": "  Muito bom!  "})
    assert r.status_code == 200 and r.json() == {"nota": 4, "comentario": "Muito bom!"}
    corpo = client.get(url(evento)).json()
    assert (corpo["media"], corpo["total"]) == (4.0, 1)
    assert corpo["avaliacoes"][0]["nome"] == "Ana" and corpo["avaliacoes"][0]["comentario"] == "Muito bom!"
    assert "email" not in corpo["avaliacoes"][0]

    client.put(url(evento, True), headers=ana, json={"nota": 2, "comentario": ""})  # edita: continua uma só
    corpo = client.get(url(evento), headers=ana).json()
    assert (corpo["total"], corpo["minha"]) == (1, {"nota": 2, "comentario": None})

    assert client.delete(url(evento, True), headers=ana).status_code == 204
    corpo = client.get(url(evento), headers=ana).json()
    assert (corpo["media"], corpo["total"], corpo["minha"]) == (None, 0, None)


@pytest.mark.parametrize("corpo", [{"nota": 0}, {"nota": 6}, {"nota": "cinco"}, {}, {"nota": 3, "comentario": "x" * 501}])
def test_dados_invalidos(client, cenario, corpo):
    _, evento, ana, *_ = cenario
    assert client.put(url(evento, True), headers=ana, json=corpo).status_code == 422


def test_media_no_relatorio_e_na_pagina_do_organizador(client, cenario, novo_usuario):
    org, evento, ana, bia, _ = cenario
    client.put(url(evento, True), headers=ana, json={"nota": 5})
    # Um convidado que recebeu o ingresso por transferência e entrou também avalia
    carla, dados_carla = novo_usuario("cliente", nome="Carla")
    meus = client.get("/ingressos/meus", headers=bia).json()
    client.post(f"/ingressos/{meus[0]['id']}/transferir", headers=bia, json={"email": dados_carla["email"]})
    novo_qr = client.get("/ingressos/meus", headers=carla).json()[0]["codigo_qr"]
    client.post("/ingressos/validar", headers=org, json={"codigo_qr": novo_qr})
    assert client.put(url(evento, True), headers=carla, json={"nota": 4}).status_code == 200

    rel = client.get(f"/relatorios/eventos/{evento}", headers=org).json()["evento"]
    assert (rel["nota_media"], rel["total_avaliacoes"]) == (4.5, 2)
    org_id = client.get(f"/eventos/{evento}").json()["organizador_id"]
    pagina = client.get(f"/organizadores/{org_id}").json()
    assert (pagina["nota_media"], pagina["total_avaliacoes"]) == (4.5, 2)


def test_admin_remove_e_contas_desativadas_somem(client, cenario, novo_usuario):
    _, evento, ana, _, dados_ana = cenario
    client.put(url(evento, True), headers=ana, json={"nota": 1, "comentario": "ofensivo"})
    admin, _ = novo_usuario("admin")
    avaliacao = client.get(url(evento)).json()["avaliacoes"][0]["id"]
    assert client.delete(f"/admin/avaliacoes/{avaliacao}", headers=ana).status_code == 403
    assert client.delete(f"/admin/avaliacoes/{avaliacao}", headers=admin).status_code == 204
    assert client.delete(f"/admin/avaliacoes/{avaliacao}", headers=admin).status_code == 404

    client.put(url(evento, True), headers=ana, json={"nota": 3})
    client.post(f"/admin/usuarios/{dados_ana['id']}/desativar", headers=admin)
    assert client.get(url(evento)).json()["total"] == 0  # conta desativada não aparece


def test_excluir_conta_apaga_a_avaliacao(client, cenario):
    _, evento, ana, *_ = cenario
    client.put(url(evento, True), headers=ana, json={"nota": 5, "comentario": "Ótimo"})
    assert client.request("DELETE", "/auth/eu", headers=ana, json={"senha": SENHA}).status_code < 300
    assert client.get(url(evento)).json()["total"] == 0


def test_rascunho_nao_tem_avaliacoes(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    from conftest import data_futura
    evento = client.post("/eventos", headers=org, json={"titulo": "Rascunho", "local": "Sala 1", "data_hora": data_futura()}).json()
    assert client.get(url(evento["id"])).status_code == 404
