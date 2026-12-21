"""Minha conta (nome e senha) e transferência de ingresso."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from app.routers import auth as rotas_auth
from app.routers import ingressos as rotas_ingressos
from conftest import SENHA, auth, engine


@pytest.fixture
def avisos(monkeypatch):
    """Guarda os e-mails de troca de senha e de transferência em vez de enviar."""
    enviados = {"senha": [], "transferencia": []}
    monkeypatch.setattr(rotas_auth, "avisar_troca_senha", lambda *a: enviados["senha"].append(a))
    monkeypatch.setattr(rotas_ingressos, "avisar_transferencia", lambda *a: enviados["transferencia"].append(a))
    return enviados


# ---------------------------------------------------------------- minha conta
def test_trocar_nome(client, novo_usuario):
    cab, _ = novo_usuario("cliente", nome="Ana")
    r = client.patch("/auth/eu", headers=cab, json={"nome": "  Ana Souza  "})
    assert r.status_code == 200 and r.json()["nome"] == "Ana Souza"
    assert client.get("/auth/eu", headers=cab).json()["nome"] == "Ana Souza"
    assert client.patch("/auth/eu", headers=cab, json={"nome": "A"}).status_code == 422


def test_trocar_senha(client, novo_usuario, avisos):
    cab, dados = novo_usuario("cliente", nome="Ana")
    r = client.post("/auth/trocar-senha", headers=cab, json={"senha_atual": SENHA, "nova_senha": "senha-nova-456"})
    assert r.status_code == 200
    novo_token = r.json()["access_token"]

    assert client.get("/auth/eu", headers=cab).status_code == 401              # login antigo encerrado
    assert client.get("/auth/eu", headers=auth(novo_token)).status_code == 200  # o novo continua valendo
    assert client.post("/auth/login", json={"email": dados["email"], "senha": SENHA}).status_code == 401
    assert client.post("/auth/login", json={"email": dados["email"], "senha": "senha-nova-456"}).status_code == 200
    assert avisos["senha"] == [(dados["email"], "Ana")]


def test_trocar_senha_com_senha_atual_errada(client, novo_usuario, avisos):
    cab, _ = novo_usuario("cliente")
    r = client.post("/auth/trocar-senha", headers=cab, json={"senha_atual": "errada-123", "nova_senha": "senha-nova-456"})
    assert r.status_code == 400 and "incorreta" in r.json()["detail"]
    assert avisos["senha"] == []
    assert client.get("/auth/eu", headers=cab).status_code == 200  # nada mudou


def test_nova_senha_igual_a_atual(client, novo_usuario):
    cab, _ = novo_usuario("cliente")
    r = client.post("/auth/trocar-senha", headers=cab, json={"senha_atual": SENHA, "nova_senha": SENHA})
    assert r.status_code == 400 and "diferente" in r.json()["detail"]


def test_senha_atual_errada_conta_no_bloqueio(client, novo_usuario):
    cab, _ = novo_usuario("cliente")
    for _ in range(rotas_auth.MAX_FALHAS_POR_EMAIL):
        client.post("/auth/trocar-senha", headers=cab, json={"senha_atual": "errada-123", "nova_senha": "senha-nova-456"})
    r = client.post("/auth/trocar-senha", headers=cab, json={"senha_atual": SENHA, "nova_senha": "senha-nova-456"})
    assert r.status_code == 429


# ------------------------------------------------------------- transferência
@pytest.fixture
def ingresso(client, novo_usuario, evento_publicado):
    """Ana com um ingresso comprado. Devolve (org, evento, cab_ana, dados_ana, ingresso)."""
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100)])
    ana, dados_ana = novo_usuario("cliente", nome="Ana")
    tipo = evento["tipos_ingresso"][0]["id"]
    pedido = client.post("/pedidos", headers=ana, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 1}]}).json()
    return org, evento, ana, dados_ana, pedido["ingressos"][0]


def transferir(client, cab, ingresso_id, email):
    return client.post(f"/ingressos/{ingresso_id}/transferir", headers=cab, json={"email": email})


def test_transferir_passa_o_ingresso_com_qr_novo(client, novo_usuario, ingresso, avisos):
    org, evento, ana, _, ing = ingresso
    beto, dados_beto = novo_usuario("cliente", nome="Beto")

    r = transferir(client, ana, ing["id"], dados_beto["email"].upper())
    assert r.status_code == 200
    novo_qr = r.json()["codigo_qr"]
    assert novo_qr != ing["codigo_qr"]

    assert client.get("/ingressos/meus", headers=ana).json() == []
    recebidos = client.get("/ingressos/meus", headers=beto).json()
    assert [i["id"] for i in recebidos] == [ing["id"]]

    # O QR antigo não entra mais; o novo entra
    assert client.post("/ingressos/validar", headers=org, json={"codigo_qr": ing["codigo_qr"]}).status_code == 404
    assert client.post("/ingressos/validar", headers=org, json={"codigo_qr": novo_qr}).status_code == 200

    assert avisos["transferencia"][0][:4] == (dados_beto["email"], "Beto", "Ana", "Show de Teste")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM transferencias")).scalar_one() == 1


def test_transferencia_nao_muda_o_relatorio(client, novo_usuario, ingresso, avisos):
    org, evento, ana, _, ing = ingresso
    antes = client.get(f"/relatorios/eventos/{evento['id']}", headers=org).json()
    _, dados_beto = novo_usuario("cliente")
    transferir(client, ana, ing["id"], dados_beto["email"])
    depois = client.get(f"/relatorios/eventos/{evento['id']}", headers=org).json()
    assert depois["evento"] == antes["evento"] and depois["vendas_por_dia"] == antes["vendas_por_dia"]


def test_nao_transfere_ingresso_de_outra_pessoa(client, novo_usuario, ingresso):
    _, _, _, _, ing = ingresso
    intruso, dados_intruso = novo_usuario("cliente")
    assert transferir(client, intruso, ing["id"], dados_intruso["email"]).status_code == 404


def test_regras_da_transferencia(client, novo_usuario, ingresso, avisos):
    org, evento, ana, dados_ana, ing = ingresso
    assert transferir(client, ana, ing["id"], dados_ana["email"]).status_code == 409          # para si mesma
    r = transferir(client, ana, ing["id"], "ninguem@teste.com")                               # sem conta
    assert r.status_code == 404 and "cadastrar" in r.json()["detail"]
    _, dados_beto = novo_usuario("cliente")
    client.post("/ingressos/validar", headers=org, json={"codigo_qr": ing["codigo_qr"]})
    r = transferir(client, ana, ing["id"], dados_beto["email"])                               # já usado
    assert r.status_code == 409 and "válidos" in r.json()["detail"]


def test_evento_passado_nao_aceita_transferencia(client, novo_usuario, ingresso):
    _, evento, ana, _, ing = ingresso
    _, dados_beto = novo_usuario("cliente")
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET data_hora = now() - interval '1 hour'"))
    assert transferir(client, ana, ing["id"], dados_beto["email"]).status_code == 409


def test_quem_recebe_respeita_o_limite(client, novo_usuario, ingresso, avisos):
    _, evento, ana, _, ing = ingresso
    beto, dados_beto = novo_usuario("cliente")
    tipo = evento["tipos_ingresso"][0]["id"]
    client.post("/pedidos", headers=beto, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 10}]})
    r = transferir(client, ana, ing["id"], dados_beto["email"])
    assert r.status_code == 409 and "limite" in r.json()["detail"]


def test_ingresso_recebido_conta_no_limite_de_quem_recebeu(client, novo_usuario, ingresso, avisos):
    _, evento, ana, _, ing = ingresso
    beto, dados_beto = novo_usuario("cliente")
    transferir(client, ana, ing["id"], dados_beto["email"])
    tipo = evento["tipos_ingresso"][0]["id"]
    r = client.post("/pedidos", headers=beto, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 10}]})
    assert r.status_code == 409  # 1 recebido + 10 = 11
    assert client.post("/pedidos", headers=ana, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 10}]}).status_code == 201


def test_cancelamento_avisa_quem_tem_o_ingresso(client, novo_usuario, ingresso, avisos, monkeypatch):
    from app.routers import eventos as rotas_eventos

    cancelamentos = []
    monkeypatch.setattr(rotas_eventos, "avisar_cancelamento", lambda *a: cancelamentos.append(a))
    org, evento, ana, _, ing = ingresso
    _, dados_beto = novo_usuario("cliente", nome="Beto")
    transferir(client, ana, ing["id"], dados_beto["email"])
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    assert [c[0] for c in cancelamentos] == [dados_beto["email"]]


def test_transferencias_simultaneas_do_mesmo_ingresso(client, novo_usuario, ingresso, avisos):
    _, _, ana, _, ing = ingresso
    destinos = [novo_usuario("cliente")[1]["email"] for _ in range(4)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        codigos = list(pool.map(lambda e: transferir(client, ana, ing["id"], e).status_code, destinos))
    assert codigos.count(200) == 1  # depois da primeira, o ingresso já não é da Ana
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM transferencias")).scalar_one() == 1


def test_historico_de_transferidos(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado()
    tipo = evento["tipos_ingresso"][0]["id"]
    ana, dados_ana = novo_usuario("cliente")
    bia, dados_bia = novo_usuario("cliente")
    caio, dados_caio = novo_usuario("cliente")
    pedido = client.post("/pedidos", headers=ana, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 2}]}).json()
    alvo = pedido["ingressos"][0]["id"]

    def passar(de, email):
        assert client.post(f"/ingressos/{alvo}/transferir", headers=de, json={"email": email}).status_code == 200

    def historico(quem):
        r = client.get("/ingressos/transferidos", headers=quem)
        assert r.status_code == 200
        return [(t["ingresso_id"], t["para"]) for t in r.json()]

    assert client.get("/ingressos/transferidos").status_code == 401
    assert historico(ana) == []
    passar(ana, dados_bia["email"])
    r = client.get("/ingressos/transferidos", headers=ana)
    assert historico(ana) == [(alvo, dados_bia["email"])] and historico(bia) == []
    novo_qr = client.get("/ingressos/meus", headers=bia).json()[0]["codigo_qr"]
    assert "codigo_qr" not in r.text and novo_qr not in r.text  # quem transferiu não vê o QR novo

    passar(bia, dados_caio["email"])  # cada pessoa vê só para quem ELA passou
    assert historico(ana) == [(alvo, dados_bia["email"])] and historico(bia) == [(alvo, dados_caio["email"])]
    passar(caio, dados_ana["email"])  # voltou: sai do histórico da Ana
    assert historico(ana) == []
    passar(ana, dados_caio["email"])  # passou de novo: aparece uma vez só, com o último destino
    assert historico(ana) == [(alvo, dados_caio["email"])]
    client.request("DELETE", "/auth/eu", headers=caio, json={"senha": SENHA})
    assert historico(ana) == [(alvo, None)]
