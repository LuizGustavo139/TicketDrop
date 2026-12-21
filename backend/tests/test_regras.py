"""Cancelamento de evento, encerramento automático e limite de ingressos por pessoa."""

import pytest
from sqlalchemy import text

from app.routers import eventos as rotas_eventos
from app.routers import pedidos as rotas_pedidos
from conftest import engine


def comprar(client, cab, *itens):
    corpo = {"itens": [{"tipo_ingresso_id": t, "quantidade": q} for t, q in itens]}
    return client.post("/pedidos", headers=cab, json=corpo)


@pytest.fixture
def avisos(monkeypatch):
    """Guarda os avisos de cancelamento em vez de enviar e-mail."""
    enviados = []
    monkeypatch.setattr(rotas_eventos, "avisar_cancelamento", lambda *args: enviados.append(args))
    return enviados


# ------------------------------------------------------------ cancelamento
def test_cancelar_cancela_ingressos_e_avisa_cada_comprador(client, novo_usuario, evento_publicado, avisos):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100), ("VIP", "120.00", 10)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    ana, dados_ana = novo_usuario("cliente", nome="Ana")
    beto, dados_beto = novo_usuario("cliente", nome="Beto")
    comprar(client, ana, (pista, 2), (vip, 1))
    comprar(client, beto, (pista, 1))

    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    assert r.status_code == 200

    for cab in (ana, beto):
        assert {i["status"] for i in client.get("/ingressos/meus", headers=cab).json()} == {"cancelado"}

    por_email = {a[0]: a for a in avisos}
    assert set(por_email) == {dados_ana["email"], dados_beto["email"]}
    email, nome, titulo, quando, quantidade, total = por_email[dados_ana["email"]]
    assert (nome, titulo, quantidade, total) == ("Ana", "Show de Teste", 3, "R$ 220,00")
    assert por_email[dados_beto["email"]][4:] == (1, "R$ 50,00")


def test_ingresso_ja_usado_nao_e_cancelado(client, novo_usuario, evento_publicado, avisos):
    org, evento = evento_publicado()
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    ingressos = comprar(client, cliente, (tipo, 2)).json()["ingressos"]
    client.post("/ingressos/validar", headers=org, json={"codigo_qr": ingressos[0]["codigo_qr"]})

    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    status = sorted(i["status"] for i in client.get("/ingressos/meus", headers=cliente).json())
    assert status == ["cancelado", "usado"]
    assert avisos[0][4] == 1  # o aviso fala só do ingresso que foi cancelado


def test_cancelamento_e_definitivo(client, evento_publicado, avisos):
    org, evento = evento_publicado()
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    for status in ("publicado", "rascunho", "encerrado"):
        r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": status})
        assert r.status_code == 409 and "cancelado" in r.json()["detail"]
    # Cancelar de novo não faz nada (nem manda e-mails outra vez)
    assert client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"}).status_code == 200
    assert avisos == []


def test_cancelar_sem_compradores_nao_manda_email(client, evento_publicado, avisos):
    org, evento = evento_publicado()
    assert client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"}).status_code == 200
    assert avisos == []


def test_email_de_cancelamento(monkeypatch):
    enviados = []
    monkeypatch.setattr(rotas_eventos.correio, "enviar_email", lambda **k: enviados.append(k))
    rotas_eventos.avisar_cancelamento("ana@teste.com", "Ana <b>", "Show", "20/01/2027 às 20:00", 2, "R$ 100,00")
    e = enviados[0]
    assert e["para"] == "ana@teste.com" and "Show" in e["assunto"]
    assert "2 ingressos" in e["texto"] and "R$ 100,00" in e["texto"]
    assert "Ana &lt;b&gt;" in e["html"]


# ------------------------------------------------------- encerramento
def passar_do_horario(evento_id, horas):
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET data_hora = now() - make_interval(hours => :h) WHERE id = :id"), {"h": horas, "id": evento_id})


def test_evento_passado_vira_encerrado(client, evento_publicado):
    org, evento = evento_publicado()
    passar_do_horario(evento["id"], 13)
    meus = client.get("/eventos/meus", headers=org).json()
    assert meus[0]["status"] == "encerrado"
    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "publicado"})
    assert r.status_code == 409 and "encerrado" in r.json()["detail"]


def test_evento_acontecendo_ainda_nao_encerra(client, evento_publicado):
    org, evento = evento_publicado()
    passar_do_horario(evento["id"], 2)  # começou há 2 horas: ainda está rolando
    assert client.get("/eventos/meus", headers=org).json()[0]["status"] == "publicado"


def test_rascunho_passado_continua_rascunho(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    from conftest import data_futura

    evento = client.post("/eventos", headers=org, json={"titulo": "Rascunho", "local": "Arena", "data_hora": data_futura()}).json()
    passar_do_horario(evento["id"], 48)
    assert client.get("/eventos/meus", headers=org).json()[0]["status"] == "rascunho"


def test_encerra_so_os_eventos_do_organizador(client, evento_publicado):
    org_a, evento_a = evento_publicado()
    org_b, evento_b = evento_publicado()
    passar_do_horario(evento_a["id"], 13)
    passar_do_horario(evento_b["id"], 13)
    client.get("/eventos/meus", headers=org_a)
    with engine.connect() as c:
        status = dict(c.execute(text("SELECT id, status FROM eventos")).all())
    assert status[evento_a["id"]] == "encerrado" and status[evento_b["id"]] == "publicado"


# --------------------------------------------------- limite por pessoa
def test_limite_soma_todas_as_compras_do_evento(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado(tipos=[("Pista", "10.00", 100), ("VIP", "20.00", 100)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    cliente, _ = novo_usuario("cliente")
    assert comprar(client, cliente, (pista, 6)).status_code == 201
    assert comprar(client, cliente, (vip, 3)).status_code == 201
    r = comprar(client, cliente, (pista, 2))  # 9 + 2 = 11
    assert r.status_code == 409
    assert "10 ingressos por pessoa" in r.json()["detail"] and "ainda pode comprar 1" in r.json()["detail"]
    assert comprar(client, cliente, (vip, 1)).status_code == 201  # exatamente 10
    r = comprar(client, cliente, (vip, 1))
    assert r.status_code == 409 and "Você já tem 10." in r.json()["detail"]


def test_limite_e_por_evento_e_por_pessoa(client, novo_usuario, evento_publicado):
    org, evento_a = evento_publicado()
    _, evento_b = evento_publicado(cabecalho=org)
    tipo_a, tipo_b = evento_a["tipos_ingresso"][0]["id"], evento_b["tipos_ingresso"][0]["id"]
    ana, _ = novo_usuario("cliente")
    beto, _ = novo_usuario("cliente")
    assert comprar(client, ana, (tipo_a, 10)).status_code == 201
    assert comprar(client, ana, (tipo_b, 10)).status_code == 201   # outro evento: conta separado
    assert comprar(client, beto, (tipo_a, 10)).status_code == 201  # outra pessoa: conta separado


def test_ingressos_cancelados_nao_contam(client, novo_usuario, evento_publicado, avisos):
    org, evento = evento_publicado()
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    comprar(client, cliente, (tipo, 10))
    with engine.begin() as c:
        c.execute(text("UPDATE ingressos SET status = 'cancelado'"))
    assert comprar(client, cliente, (tipo, 10)).status_code == 201


def test_compras_simultaneas_da_mesma_pessoa_respeitam_o_limite(client, novo_usuario, evento_publicado):
    from concurrent.futures import ThreadPoolExecutor

    _, evento = evento_publicado(tipos=[("Pista", "10.00", 100)])
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    with ThreadPoolExecutor(max_workers=4) as pool:
        codigos = list(pool.map(lambda _: comprar(client, cliente, (tipo, 4)).status_code, range(4)))
    assert codigos.count(201) == 2  # 4 + 4 = 8; a terceira passaria de 10
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM ingressos")).scalar_one() == 8
    assert client.get(f"/eventos/{evento['id']}").json()["limite_por_pessoa"] == 10  # o padrão
