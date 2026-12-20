"""Placar da entrada e lista de compradores."""
import pytest

from app.routers import ingressos as rotas_ingressos


def comprar(client, cab, tipo_id, qtd):
    r = client.post("/pedidos", headers=cab, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": qtd}]})
    assert r.status_code == 201, r.text
    return r.json()["ingressos"]


def validar(client, org, codigo, evento_id=None):
    corpo = {"codigo_qr": codigo}
    if evento_id is not None:
        corpo["evento_id"] = evento_id
    return client.post("/ingressos/validar", headers=org, json=corpo)


@pytest.fixture
def cenario(client, novo_usuario, evento_publicado):
    """Evento com 3 ingressos da Ana e 1 do Beto."""
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100), ("VIP", "120.00", 10)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    ana, dados_ana = novo_usuario("cliente", nome="Ana")
    beto, dados_beto = novo_usuario("cliente", nome="Beto")
    ingressos_ana = comprar(client, ana, pista, 3)
    ingressos_beto = comprar(client, beto, vip, 1)
    return org, evento, ingressos_ana, ingressos_beto, dados_ana, dados_beto


# ------------------------------------------------------------------ placar
def test_placar_comeca_zerado(client, cenario):
    org, evento, *_ = cenario
    p = client.get(f"/relatorios/eventos/{evento['id']}/placar", headers=org).json()
    assert (p["entraram"], p["total"], p["ultimas"]) == (0, 4, [])


def test_validacao_devolve_dono_e_placar(client, cenario):
    org, evento, ing_ana, ing_beto, *_ = cenario
    r = validar(client, org, ing_ana[0]["codigo_qr"], evento["id"])
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["dono"] == "Ana"
    assert (corpo["placar"]["entraram"], corpo["placar"]["total"]) == (1, 4)

    validar(client, org, ing_beto[0]["codigo_qr"], evento["id"])
    p = client.get(f"/relatorios/eventos/{evento['id']}/placar", headers=org).json()
    assert p["entraram"] == 2
    assert [(u["nome"], u["tipo"]) for u in p["ultimas"]] == [("Beto", "VIP"), ("Ana", "Pista")]  # mais recente primeiro


def test_placar_nao_conta_cancelados(client, cenario, monkeypatch):
    from app.routers import eventos as rotas_eventos

    monkeypatch.setattr(rotas_eventos, "avisar_cancelamento", lambda *a: None)
    org, evento, ing_ana, *_ = cenario
    validar(client, org, ing_ana[0]["codigo_qr"])
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    p = client.get(f"/relatorios/eventos/{evento['id']}/placar", headers=org).json()
    assert (p["entraram"], p["total"]) == (1, 1)  # só o ingresso usado continua contando


def test_recusa_ingresso_de_outro_evento_do_mesmo_organizador(client, novo_usuario, cenario, evento_publicado):
    org, evento_a, ing_ana, *_ = cenario
    _, evento_b = evento_publicado(cabecalho=org)
    r = validar(client, org, ing_ana[0]["codigo_qr"], evento_b["id"])
    assert r.status_code == 409 and "outro evento" in r.json()["detail"] and "Show de Teste" in r.json()["detail"]
    # Não marcou como usado: na portaria certa ele ainda entra
    assert validar(client, org, ing_ana[0]["codigo_qr"], evento_a["id"]).status_code == 200


def test_sem_evento_informado_continua_funcionando(client, cenario):
    org, _, ing_ana, *_ = cenario
    assert validar(client, org, ing_ana[0]["codigo_qr"]).status_code == 200


def test_ingresso_ja_usado_diz_de_quem_e(client, cenario):
    org, evento, ing_ana, *_ = cenario
    validar(client, org, ing_ana[0]["codigo_qr"], evento["id"])
    r = validar(client, org, ing_ana[0]["codigo_qr"], evento["id"])
    assert r.status_code == 409 and "já utilizado" in r.json()["detail"] and "Ana" in r.json()["detail"]


def test_placar_e_compradores_so_para_o_dono(client, novo_usuario, cenario):
    _, evento, *_ = cenario
    outro, _ = novo_usuario("organizador")
    cliente, _ = novo_usuario("cliente")
    for cab in (outro, cliente):
        assert client.get(f"/relatorios/eventos/{evento['id']}/placar", headers=cab).status_code == 403
        assert client.get(f"/relatorios/eventos/{evento['id']}/compradores", headers=cab).status_code == 403
    org = cenario[0]
    assert client.get("/relatorios/eventos/999/placar", headers=org).status_code == 404


# ------------------------------------------------------------- compradores
def test_lista_de_compradores(client, cenario):
    org, evento, ing_ana, ing_beto, dados_ana, dados_beto = cenario
    validar(client, org, ing_beto[0]["codigo_qr"])
    lista = client.get(f"/relatorios/eventos/{evento['id']}/compradores", headers=org).json()
    assert len(lista) == 4
    assert [c["nome"] for c in lista] == ["Ana", "Ana", "Ana", "Beto"]  # ordem alfabética
    beto = lista[-1]
    assert beto["email"] == dados_beto["email"] and beto["tipo"] == "VIP" and beto["preco_pago"] == "120.00"
    assert beto["status"] == "usado" and beto["usado_em"] and beto["comprado_por"] is None
    assert beto["codigo"] == ing_beto[0]["codigo_qr"][:8]


def test_compradores_mostra_transferencia(client, novo_usuario, cenario, monkeypatch):
    monkeypatch.setattr(rotas_ingressos, "avisar_transferencia", lambda *a: None)
    org, evento, ing_ana, *_ = cenario
    ana_cab = client.post("/auth/login", json={"email": cenario[4]["email"], "senha": "senha-de-teste-123"}).json()["access_token"]
    _, dados_caio = novo_usuario("cliente", nome="Caio")
    client.post(f"/ingressos/{ing_ana[0]['id']}/transferir", headers={"Authorization": f"Bearer {ana_cab}"}, json={"email": dados_caio["email"]})
    lista = client.get(f"/relatorios/eventos/{evento['id']}/compradores", headers=org).json()
    caio = [c for c in lista if c["nome"] == "Caio"]
    assert len(caio) == 1 and caio[0]["comprado_por"] == "Ana" and caio[0]["email"] == dados_caio["email"]
