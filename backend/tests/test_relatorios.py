"""Relatórios: a receita usa o preço PAGO em cada ingresso, não o preço atual."""
from decimal import Decimal


def comprar(client, cab, tipo_id, qtd):
    r = client.post("/pedidos", headers=cab, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": qtd}]})
    assert r.status_code == 201, r.text
    return r.json()


def mudar_preco(client, org, evento_id, tipo_id, preco):
    r = client.patch(f"/eventos/{evento_id}/tipos-ingresso/{tipo_id}", headers=org, json={"preco": preco})
    assert r.status_code == 200, r.text


def test_receita_nao_muda_quando_o_preco_muda(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100), ("VIP", "200.00", 10)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    cliente, _ = novo_usuario("cliente")

    comprar(client, cliente, pista, 2)   # 2 x 50 = 100
    comprar(client, cliente, vip, 1)     # 1 x 200 = 200
    mudar_preco(client, org, evento["id"], pista, "80.00")
    comprar(client, cliente, pista, 1)   # 1 x 80 (preço novo) = 80

    rel = client.get(f"/relatorios/eventos/{evento['id']}", headers=org).json()
    por_tipo = {t["nome"]: t for t in rel["tipos"]}
    assert Decimal(por_tipo["Pista"]["receita"]) == Decimal("180.00")  # 50 + 50 + 80, e não 3 x 80
    assert Decimal(por_tipo["Pista"]["preco"]) == Decimal("80.00")     # coluna "preço" mostra o atual
    assert Decimal(por_tipo["VIP"]["receita"]) == Decimal("200.00")
    assert Decimal(rel["evento"]["receita"]) == Decimal("380.00")
    assert sum(Decimal(d["receita"]) for d in rel["vendas_por_dia"]) == Decimal("380.00")
    assert sum(d["ingressos"] for d in rel["vendas_por_dia"]) == 4

    geral = client.get("/relatorios/eventos", headers=org).json()
    assert Decimal(geral["receita"]) == Decimal("380.00")
    assert Decimal(geral["eventos"][0]["receita"]) == Decimal("380.00")
    assert geral["ingressos_vendidos"] == 4


def test_receita_igual_ao_total_dos_pedidos(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "33.33", 100)])
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    totais = [Decimal(comprar(client, cliente, tipo, q)["valor_total"]) for q in (1, 3)]
    mudar_preco(client, org, evento["id"], tipo, "0.00")  # virou gratuito depois
    rel = client.get(f"/relatorios/eventos/{evento['id']}", headers=org).json()
    assert Decimal(rel["evento"]["receita"]) == sum(totais) == Decimal("133.32")


def test_evento_sem_vendas_tem_receita_zero(client, evento_publicado):
    org, evento = evento_publicado()
    geral = client.get("/relatorios/eventos", headers=org).json()
    assert Decimal(geral["receita"]) == 0 and Decimal(geral["eventos"][0]["receita"]) == 0
    rel = client.get(f"/relatorios/eventos/{evento['id']}", headers=org).json()
    assert Decimal(rel["tipos"][0]["receita"]) == 0 and rel["vendas_por_dia"] == []


def test_meus_ingressos_mostra_o_preco_pago(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100)])
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    comprar(client, cliente, tipo, 1)
    mudar_preco(client, org, evento["id"], tipo, "99.00")
    ingresso = client.get("/ingressos/meus", headers=cliente).json()[0]
    assert Decimal(ingresso["preco_pago"]) == Decimal("50.00")
    assert Decimal(ingresso["tipo_ingresso"]["preco"]) == Decimal("99.00")


def test_relatorio_de_outro_organizador(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado()
    outro, _ = novo_usuario("organizador")
    assert client.get(f"/relatorios/eventos/{evento['id']}", headers=outro).status_code == 403
    assert client.get("/relatorios/eventos/999", headers=outro).status_code == 404


def test_cancelados_saem_da_receita_e_aparecem_separados(client, novo_usuario, evento_publicado, monkeypatch):
    from app.routers import eventos as rotas_eventos

    monkeypatch.setattr(rotas_eventos, "avisar_cancelamento", lambda *a: None)
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100)])
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    ingressos = comprar(client, cliente, tipo, 3)["ingressos"]
    client.post("/ingressos/validar", headers=org, json={"codigo_qr": ingressos[0]["codigo_qr"]})  # 1 usado
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})        # 2 cancelados

    rel = client.get(f"/relatorios/eventos/{evento['id']}", headers=org).json()
    assert rel["evento"]["ingressos_vendidos"] == 1 and rel["evento"]["ingressos_cancelados"] == 2
    assert Decimal(rel["evento"]["receita"]) == Decimal("50.00")
    assert rel["tipos"][0]["quantidade_vendida"] == 1 and rel["tipos"][0]["ingressos_cancelados"] == 2
    assert sum(d["ingressos"] for d in rel["vendas_por_dia"]) == 1

    # Nos totais gerais, o evento cancelado não entra (nem o ingresso que já tinha sido usado)
    geral = client.get("/relatorios/eventos", headers=org).json()
    assert geral["ingressos_vendidos"] == 0 and geral["ingressos_cancelados"] == 2
    assert Decimal(geral["receita"]) == Decimal("0")
