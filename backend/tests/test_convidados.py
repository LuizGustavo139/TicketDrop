"""Limite de ingressos por pessoa (escolhido pelo organizador) e nome dos convidados."""
import pytest

from conftest import EMAILS_COMPRA, data_futura


def _comprar(client, quem, *itens):
    """itens: (tipo_id, quantidade, [nomes]). Sempre manda `convidados`, sem preenchimento automático."""
    corpo = {"itens": [{"tipo_ingresso_id": t, "quantidade": q, "convidados": nomes} for t, q, nomes in itens]}
    return client.post("/pedidos", headers=quem, json=corpo)


@pytest.fixture
def cenario(client, evento_publicado, novo_usuario):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 50), ("VIP", "120.00", 10)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    cliente, dados = novo_usuario("cliente", nome="Carla")
    return org, evento["id"], pista, vip, cliente, dados


# ------------------------------------------------------------- limite por pessoa
def test_limite_padrao_e_escolhido_pelo_organizador(client, cenario, novo_usuario):
    org, evento, pista, _, cliente, _ = cenario
    assert client.get(f"/eventos/{evento}").json()["limite_por_pessoa"] == 10
    r = client.patch(f"/eventos/{evento}", headers=org, json={"limite_por_pessoa": 1})
    assert r.status_code == 200 and r.json()["limite_por_pessoa"] == 1

    assert _comprar(client, cliente, (pista, 1, [])).status_code == 201
    r = _comprar(client, cliente, (pista, 1, []))
    assert r.status_code == 409 and "Limite de 1 ingresso por pessoa" in r.json()["detail"]
    r = _comprar(client, novo_usuario("cliente")[0], (pista, 2, ["Ana Souza"]))
    assert r.status_code == 409  # mesmo com nome, o limite é da conta


@pytest.mark.parametrize("valor", [0, 11, "dez"])
def test_limite_invalido(client, cenario, valor):
    org, evento, *_ = cenario
    assert client.patch(f"/eventos/{evento}", headers=org, json={"limite_por_pessoa": valor}).status_code == 422


def test_criar_evento_com_limite(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    corpo = {"titulo": "Workshop", "local": "Sala 1", "data_hora": data_futura(), "limite_por_pessoa": 2}
    r = client.post("/eventos", headers=org, json=corpo)
    assert r.status_code == 201 and r.json()["limite_por_pessoa"] == 2


def test_transferencia_respeita_o_limite_do_evento(client, cenario, novo_usuario):
    org, evento, pista, _, cliente, _ = cenario
    client.patch(f"/eventos/{evento}", headers=org, json={"limite_por_pessoa": 1})
    amiga, dados_amiga = novo_usuario("cliente")
    _comprar(client, amiga, (pista, 1, []))
    ingresso = _comprar(client, cliente, (pista, 1, [])).json()["ingressos"][0]["id"]
    r = client.post(f"/ingressos/{ingresso}/transferir", headers=cliente, json={"email": dados_amiga["email"]})
    assert r.status_code == 409 and "limite de 1" in r.json()["detail"]


# ------------------------------------------------------------------ convidados
def test_cada_ingresso_extra_precisa_de_nome(client, cenario):
    _, _, pista, vip, cliente, _ = cenario
    r = _comprar(client, cliente, (pista, 3, ["Ana Souza"]))
    assert r.status_code == 422 and "nome de cada convidado" in r.json()["detail"]
    r = _comprar(client, cliente, (pista, 1, []), (vip, 1, []))  # dois tipos, os dois sem nome
    assert r.status_code == 422
    r = _comprar(client, cliente, (pista, 1, ["Ana", "Bia"]))
    assert r.status_code == 422 and "mais nomes" in r.json()["detail"]
    assert _comprar(client, cliente, (pista, 2, ["A"])).status_code == 422  # nome curto demais
    assert client.get("/ingressos/meus", headers=cliente).json() == []


def test_nomes_ficam_nos_ingressos_e_aparecem_para_o_organizador(client, cenario):
    org, evento, pista, vip, cliente, dados = cenario
    r = _comprar(client, cliente, (pista, 2, ["  Ana Souza  "]), (vip, 1, ["Bruno Lima"]))
    assert r.status_code == 201, r.text
    nomes = sorted((i["tipo_ingresso"]["nome"], i["nome_convidado"] or "") for i in r.json()["ingressos"])
    assert nomes == [("Pista", ""), ("Pista", "Ana Souza"), ("VIP", "Bruno Lima")]  # nome sem espaços sobrando

    compradores = client.get(f"/relatorios/eventos/{evento}/compradores", headers=org).json()
    assert sorted((c["nome"], c["convidado"] or "") for c in compradores) == [
        ("Carla", ""), ("Carla", "Ana Souza"), ("Carla", "Bruno Lima")]

    resumo = EMAILS_COMPRA[0][2]
    assert sorted(resumo["eventos"][0]["convidados"].values()) == ["Ana Souza", "Bruno Lima"]


def test_comprar_so_para_convidados(client, cenario):
    """Dá para não ficar com nenhum ingresso para si: todos com nome."""
    _, _, pista, _, cliente, _ = cenario
    r = _comprar(client, cliente, (pista, 2, ["Ana Souza", "Bruno Lima"]))
    assert r.status_code == 201
    assert all(i["nome_convidado"] for i in r.json()["ingressos"])


def test_validacao_mostra_o_convidado(client, cenario):
    org, evento, pista, _, cliente, _ = cenario
    ingressos = _comprar(client, cliente, (pista, 2, ["Ana Souza"])).json()["ingressos"]
    da_ana = next(i for i in ingressos if i["nome_convidado"])
    r = client.post("/ingressos/validar", headers=org, json={"codigo_qr": da_ana["codigo_qr"], "evento_id": evento})
    assert r.status_code == 200
    assert (r.json()["dono"], r.json()["convidado"]) == ("Carla", "Ana Souza")
    assert r.json()["placar"]["ultimas"][0]["nome"] == "Ana Souza"
    r = client.post("/ingressos/validar", headers=org, json={"codigo_qr": da_ana["codigo_qr"]})
    assert r.status_code == 409 and "Ana Souza" in r.json()["detail"]


def test_transferir_apaga_o_nome_do_convidado(client, cenario, novo_usuario):
    _, _, pista, _, cliente, _ = cenario
    ingressos = _comprar(client, cliente, (pista, 2, ["Ana Souza"])).json()["ingressos"]
    da_ana = next(i for i in ingressos if i["nome_convidado"])
    ana, dados_ana = novo_usuario("cliente", nome="Ana Souza")
    r = client.post(f"/ingressos/{da_ana['id']}/transferir", headers=cliente, json={"email": dados_ana["email"]})
    assert r.status_code == 200 and r.json()["nome_convidado"] is None
