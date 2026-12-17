"""E-mail de confirmação enviado depois da compra."""
from app.routers import pedidos as rotas_pedidos
from conftest import EMAILS_COMPRA, ENVIAR_INGRESSOS_REAL


def test_compra_envia_email_com_resumo(client, novo_usuario, evento_publicado):
    org, evento_a = evento_publicado(tipos=[("Pista", "50.00", 100), ("VIP", "120.00", 10)])
    _, evento_b = evento_publicado(tipos=[("Geral", "30.00", 100)], cabecalho=org)
    pista, vip = (t["id"] for t in evento_a["tipos_ingresso"])
    geral = evento_b["tipos_ingresso"][0]["id"]
    cliente, dados = novo_usuario("cliente", nome="Ana")

    r = client.post("/pedidos", headers=cliente, json={"itens": [
        {"tipo_ingresso_id": pista, "quantidade": 2},
        {"tipo_ingresso_id": vip, "quantidade": 1},
        {"tipo_ingresso_id": geral, "quantidade": 1},
    ]})
    assert r.status_code == 201
    pedido = r.json()

    assert len(EMAILS_COMPRA) == 1
    email, nome, resumo = EMAILS_COMPRA[0]
    assert (email, nome) == (dados["email"], "Ana")
    assert resumo["numero"] == pedido["id"] and resumo["total"] == "R$ 250,00"
    assert len(resumo["eventos"]) == 2
    codigos = [c for ev in resumo["eventos"] for c in ev["codigos"]]
    assert sorted(codigos) == sorted(i["codigo_qr"] for i in pedido["ingressos"])
    itens = {nome_tipo: (qtd, valor) for ev in resumo["eventos"] for nome_tipo, qtd, valor in ev["itens"]}
    assert itens == {"Pista": (2, "R$ 100,00"), "VIP": (1, "R$ 120,00"), "Geral": (1, "R$ 30,00")}


def test_compra_recusada_nao_envia_email(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado(tipos=[("Pista", "10.00", 1)])
    tipo = evento["tipos_ingresso"][0]["id"]
    cliente, _ = novo_usuario("cliente")
    assert client.post("/pedidos", headers=cliente, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 2}]}).status_code == 409
    assert EMAILS_COMPRA == []


def test_conteudo_do_email(monkeypatch):
    enviados = []
    monkeypatch.setattr(rotas_pedidos.correio, "enviar_email", lambda **k: enviados.append(k))
    monkeypatch.setattr(rotas_pedidos.settings, "frontend_url", "https://site.exemplo")
    resumo = {"numero": 7, "total": "R$ 100,00", "eventos": [{
        "titulo": "Show <Rock>", "quando": "20/01/2027 às 20:00", "local": "Arena",
        "itens": [("Pista", 2, "R$ 100,00")], "codigos": ["aaaa-1111", "bbbb-2222"],
    }]}
    ENVIAR_INGRESSOS_REAL("ana@teste.com", "Ana", resumo)  # a função de verdade
    e = enviados[0]
    assert e["para"] == "ana@teste.com" and "7" in e["assunto"]
    for trecho in ("Show <Rock>", "2x Pista", "aaaa-1111", "bbbb-2222", "R$ 100,00", "https://site.exemplo/meus-ingressos.html"):
        assert trecho in e["texto"]
    assert "Show &lt;Rock&gt;" in e["html"] and "bbbb-2222" in e["html"]
