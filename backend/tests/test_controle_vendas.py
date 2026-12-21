"""Controle de vendas: período de venda, cupons e cancelamento pelo cliente."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.database import engine
from conftest import EMAILS_COMPRA, SENHA, data_futura


def _em(**kw) -> str:
    return (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()


def _sql(comando, **valores):
    with engine.begin() as conexao:
        return conexao.execute(text(comando), valores)


def _comprar(client, quem, tipo_id, qtd=1, **extra):
    return client.post("/pedidos", headers=quem, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": qtd}], **extra})


def _tipo(client, evento_id):
    return client.get(f"/eventos/{evento_id}").json()["tipos_ingresso"][0]


def _cupom(client, org, evento_id, **dados):
    corpo = {"codigo": "amigos10", "tipo": "percentual", "valor": "10", **dados}
    return client.post(f"/eventos/{evento_id}/cupons", headers=org, json=corpo)


@pytest.fixture
def cenario(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 5)])
    cliente, dados = novo_usuario("cliente", nome="Ana")
    return org, evento["id"], evento["tipos_ingresso"][0]["id"], cliente, dados


# ------------------------------------------------------------ período de venda
def test_lote_abre_e_fecha_sozinho(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    url = f"/eventos/{evento}/tipos-ingresso/{tipo}"
    assert _tipo(client, evento)["situacao_venda"] == "aberta"

    r = client.patch(url, headers=org, json={"vendas_inicio": _em(days=2)})
    assert r.status_code == 200 and r.json()["situacao_venda"] == "em_breve"
    r = _comprar(client, cliente, tipo)
    assert r.status_code == 409 and "abre em" in r.json()["detail"]

    # A data chegou: abre sem ninguém fazer nada
    _sql("UPDATE tipos_ingresso SET vendas_inicio = now() - interval '1 minute' WHERE id = :t", t=tipo)
    assert _comprar(client, cliente, tipo).status_code == 201

    _sql("UPDATE tipos_ingresso SET vendas_inicio = NULL, vendas_fim = now() - interval '1 second' WHERE id = :t", t=tipo)
    assert _tipo(client, evento)["situacao_venda"] == "encerrada"
    r = _comprar(client, cliente, tipo)
    assert r.status_code == 409 and "encerrada" in r.json()["detail"]

    # null tira o limite
    assert client.patch(url, headers=org, json={"vendas_fim": None}).json()["situacao_venda"] == "aberta"


def test_fim_das_vendas_depois_do_inicio(client, cenario):
    org, evento, tipo, *_ = cenario
    base = f"/eventos/{evento}/tipos-ingresso"
    novo = {"nome": "2º lote", "preco": "60", "quantidade_total": 10}
    assert client.post(base, headers=org, json={**novo, "vendas_inicio": _em(days=3), "vendas_fim": _em(days=2)}).status_code == 422
    # Sem fuso = horário de Brasília
    r = client.post(base, headers=org, json={**novo, "vendas_inicio": data_futura(2), "vendas_fim": data_futura(4)})
    assert r.status_code == 201 and r.json()["situacao_venda"] == "em_breve"
    # Mudar só um lado compara com o que já estava salvo
    assert client.patch(f"{base}/{r.json()['id']}", headers=org, json={"vendas_fim": _em(days=1)}).status_code == 422


# ---------------------------------------------------------------------- cupons
def test_cupom_percentual(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    r = _cupom(client, org, evento)
    assert r.status_code == 201 and r.json()["codigo"] == "AMIGOS10" and r.json()["usos"] == 0
    assert client.post(f"/eventos/{evento}/cupons/conferir", headers=cliente, json={"codigo": " Amigos10 "}).json()["valor"] == "10.00"

    p = _comprar(client, cliente, tipo, 2, cupom="amigos10")
    assert p.status_code == 201, p.text
    p = p.json()
    assert (p["valor_total"], p["desconto"], p["cupom_codigo"]) == ("95.00", "5.00", "AMIGOS10")
    assert sorted(i["preco_pago"] for i in p["ingressos"]) == ["45.00", "50.00"]  # só um com desconto
    assert client.get(f"/eventos/{evento}/cupons", headers=org).json()[0]["usos"] == 1
    assert client.get(f"/relatorios/eventos/{evento}", headers=org).json()["evento"]["receita"] == "95.00"
    assert EMAILS_COMPRA[0][2]["desconto"] == "R$ 5,00 (cupom AMIGOS10)"


def test_cupom_em_reais_nao_fica_negativo(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    _cupom(client, org, evento, codigo="MENOS80", tipo="valor", valor="80")
    p = _comprar(client, cliente, tipo, 2, cupom="MENOS80").json()
    assert (p["valor_total"], p["desconto"]) == ("50.00", "50.00")


def test_desconto_vai_para_o_ingresso_mais_caro(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 5), ("VIP", "120.00", 5)])
    pista, vip = (t["id"] for t in evento["tipos_ingresso"])
    cliente, _ = novo_usuario("cliente")
    _cupom(client, org, evento["id"])
    itens = [{"tipo_ingresso_id": pista, "quantidade": 1}, {"tipo_ingresso_id": vip, "quantidade": 2}]
    p = client.post("/pedidos", headers=cliente, json={"itens": itens, "cupom": "AMIGOS10"}).json()
    assert (p["valor_total"], p["desconto"]) == ("278.00", "12.00")
    assert sorted(i["preco_pago"] for i in p["ingressos"]) == ["108.00", "120.00", "50.00"]


def test_um_cupom_por_conta(client, cenario, novo_usuario):
    org, evento, tipo, cliente, _ = cenario
    _cupom(client, org, evento)
    _cupom(client, org, evento, codigo="OUTRO", valor="20")
    ingresso = _comprar(client, cliente, tipo, cupom="AMIGOS10").json()["ingressos"][0]["id"]
    for codigo in ("AMIGOS10", "OUTRO"):  # nem o mesmo, nem outro cupom do evento
        r = _comprar(client, cliente, tipo, cupom=codigo)
        assert r.status_code == 409 and "um por conta" in r.json()["detail"]
        assert client.post(f"/eventos/{evento}/cupons/conferir", headers=cliente, json={"codigo": codigo}).status_code == 409
    assert _comprar(client, cliente, tipo).status_code == 201  # sem cupom, pode
    assert _comprar(client, novo_usuario("cliente")[0], tipo, cupom="AMIGOS10").status_code == 201
    # Cancelou a compra com cupom: pode usar de novo
    client.post(f"/ingressos/{ingresso}/cancelar", headers=cliente)
    assert _comprar(client, cliente, tipo, cupom="OUTRO").status_code == 201


def test_um_cupom_por_conta_em_compras_simultaneas(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    _cupom(client, org, evento)
    with ThreadPoolExecutor(4) as grupo:
        codigos = list(grupo.map(lambda _: _comprar(client, cliente, tipo, cupom="AMIGOS10").status_code, range(4)))
    assert sorted(codigos) == [201, 409, 409, 409]


def test_cupom_recusado_nao_vende_nem_conta(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    cupom = _cupom(client, org, evento).json()["id"]
    conferir = f"/eventos/{evento}/cupons/conferir"

    def recusa(status):
        assert _comprar(client, cliente, tipo, cupom="AMIGOS10").status_code == status
        assert client.post(conferir, headers=cliente, json={"codigo": "AMIGOS10"}).status_code == status

    assert _comprar(client, cliente, tipo, cupom="NAOEXISTE").status_code == 404
    client.patch(f"/eventos/{evento}/cupons/{cupom}", headers=org, json={"ativo": False})
    recusa(404)
    client.patch(f"/eventos/{evento}/cupons/{cupom}", headers=org, json={"ativo": True})
    _sql("UPDATE cupons SET valido_ate = now() - interval '1 second'")
    recusa(409)
    _sql("UPDATE cupons SET valido_ate = NULL, limite_usos = 3, usos = 3")
    recusa(409)
    assert _tipo(client, evento)["quantidade_vendida"] == 0
    assert client.get(f"/eventos/{evento}/cupons", headers=org).json()[0]["usos"] == 3


def test_cupom_so_vale_no_proprio_evento(client, cenario, evento_publicado):
    org, evento, tipo, cliente, _ = cenario
    _cupom(client, org, evento)
    _, outro = evento_publicado(tipos=[("Geral", "30.00", 5), ("Grátis", "0", 5)], cabecalho=org)
    geral, gratis = (t["id"] for t in outro["tipos_ingresso"])
    assert _comprar(client, cliente, geral, cupom="AMIGOS10").status_code == 404
    itens = [{"tipo_ingresso_id": t, "quantidade": 1} for t in (tipo, geral)]
    assert client.post("/pedidos", headers=cliente, json={"itens": itens, "cupom": "AMIGOS10"}).status_code == 422
    # Ingresso grátis: não gasta o cupom à toa
    _cupom(client, org, outro["id"], codigo="GRATIS")
    assert _comprar(client, cliente, gratis, cupom="GRATIS").status_code == 409


@pytest.mark.parametrize("dados", [
    {"codigo": "ab"}, {"codigo": "com espaço"}, {"valor": "0"}, {"valor": "101"},
    {"tipo": "outro"}, {"limite_usos": 0}, {"valido_ate": "2020-01-01T10:00:00"},
])
def test_cupom_invalido(client, cenario, dados):
    org, evento, *_ = cenario
    assert _cupom(client, org, evento, **dados).status_code == 422


def test_cupom_permissoes_e_edicao(client, cenario, novo_usuario):
    org, evento, tipo, cliente, _ = cenario
    outro_org, _ = novo_usuario("organizador")
    assert _cupom(client, cliente, evento).status_code == 403
    assert _cupom(client, outro_org, evento).status_code == 403
    assert client.get(f"/eventos/{evento}/cupons", headers=outro_org).status_code == 403
    cupom = _cupom(client, org, evento).json()["id"]
    assert _cupom(client, org, evento, codigo="AMIGOS10").status_code == 409  # repetido
    url = f"/eventos/{evento}/cupons/{cupom}"
    assert client.delete(url, headers=outro_org).status_code == 403

    outra, _ = novo_usuario("cliente")
    _comprar(client, cliente, tipo, cupom="AMIGOS10")
    _comprar(client, outra, tipo, cupom="AMIGOS10")
    assert client.patch(url, headers=org, json={"limite_usos": 1}).status_code == 409  # já usado 2 vezes
    assert client.patch(url, headers=org, json={"limite_usos": 2}).status_code == 200
    assert client.delete(url, headers=org).status_code == 409  # usado: só desativar

    livre = _cupom(client, org, evento, codigo="LIVRE").json()["id"]
    assert client.delete(f"/eventos/{evento}/cupons/{livre}", headers=org).status_code == 204


def test_limite_do_cupom_com_compras_simultaneas(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100)])
    tipo = evento["tipos_ingresso"][0]["id"]
    _cupom(client, org, evento["id"], limite_usos=3)
    pessoas = [novo_usuario("cliente")[0] for _ in range(8)]
    with ThreadPoolExecutor(8) as grupo:
        codigos = list(grupo.map(lambda p: _comprar(client, p, tipo, cupom="AMIGOS10").status_code, pessoas))
    assert sorted(codigos) == [201] * 3 + [409] * 5
    assert client.get(f"/eventos/{evento['id']}/cupons", headers=org).json()[0]["usos"] == 3


# ---------------------------------------------------------------- cancelamento
def test_cancelar_devolve_a_vaga(client, cenario, novo_usuario, monkeypatch):
    from app.routers import ingressos as rotas

    avisos = []
    monkeypatch.setattr(rotas, "avisar_cancelamento_ingresso", lambda *a: avisos.append(a))
    org, evento, tipo, cliente, dados = cenario
    ingressos = _comprar(client, cliente, tipo, 5).json()["ingressos"]
    alvo = ingressos[0]
    assert alvo["cancelavel_ate"]
    outra, _ = novo_usuario("cliente")
    assert _comprar(client, outra, tipo).status_code == 409  # esgotado
    assert client.post(f"/ingressos/{alvo['id']}/cancelar", headers=outra).status_code == 404

    r = client.post(f"/ingressos/{alvo['id']}/cancelar", headers=cliente)
    assert r.status_code == 200 and r.json()["status"] == "cancelado" and r.json()["cancelavel_ate"] is None
    assert len(avisos) == 1 and avisos[0][0] == dados["email"] and avisos[0][-1] == "R$ 50,00"
    assert client.post(f"/ingressos/{alvo['id']}/cancelar", headers=cliente).status_code == 409
    assert client.post("/ingressos/validar", headers=org, json={"codigo_qr": alvo["codigo_qr"]}).status_code == 409

    assert _tipo(client, evento)["disponiveis"] == 1
    assert _comprar(client, outra, tipo).status_code == 201
    resumo = client.get(f"/relatorios/eventos/{evento}", headers=org).json()["evento"]
    assert (resumo["ingressos_vendidos"], resumo["ingressos_cancelados"], resumo["receita"]) == (5, 1, "250.00")


def test_prazo_ingresso_usado_e_transferido(client, cenario, novo_usuario):
    org, evento, tipo, cliente, _ = cenario
    usado, passado, meu = _comprar(client, cliente, tipo, 3).json()["ingressos"]
    client.post("/ingressos/validar", headers=org, json={"codigo_qr": usado["codigo_qr"]})
    assert client.post(f"/ingressos/{usado['id']}/cancelar", headers=cliente).status_code == 409

    amiga, dados = novo_usuario("cliente")
    client.post(f"/ingressos/{passado['id']}/transferir", headers=cliente, json={"email": dados["email"]})
    r = client.post(f"/ingressos/{passado['id']}/cancelar", headers=amiga)
    assert r.status_code == 409 and "transferido" in r.json()["detail"]
    assert client.get("/ingressos/meus", headers=amiga).json()[0]["cancelavel_ate"] is None
    assert client.post(f"/ingressos/{passado['id']}/cancelar", headers=cliente).status_code == 404

    _sql("UPDATE eventos SET data_hora = now() + interval '23 hours'")
    r = client.post(f"/ingressos/{meu['id']}/cancelar", headers=cliente)
    assert r.status_code == 409 and "prazo" in r.json()["detail"]


def test_uso_do_cupom_volta_se_a_compra_inteira_for_cancelada(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    _cupom(client, org, evento, limite_usos=1)
    a, b = _comprar(client, cliente, tipo, 2, cupom="AMIGOS10").json()["ingressos"]
    usos = lambda: client.get(f"/eventos/{evento}/cupons", headers=org).json()[0]["usos"]  # noqa: E731
    client.post(f"/ingressos/{a['id']}/cancelar", headers=cliente)
    assert usos() == 1
    client.post(f"/ingressos/{b['id']}/cancelar", headers=cliente)
    assert usos() == 0


def test_cancelamentos_simultaneos(client, cenario):
    """O mesmo ingresso em vários cliques, e todos os ingressos da compra de uma vez."""
    org, evento, tipo, cliente, _ = cenario
    _cupom(client, org, evento)
    ids = [i["id"] for i in _comprar(client, cliente, tipo, 4, cupom="AMIGOS10").json()["ingressos"]]
    with ThreadPoolExecutor(8) as grupo:
        codigos = list(grupo.map(lambda i: client.post(f"/ingressos/{i}/cancelar", headers=cliente).status_code, ids * 2))
    assert sorted(codigos) == [200] * 4 + [409] * 4
    assert _tipo(client, evento)["quantidade_vendida"] == 0
    assert client.get(f"/eventos/{evento}/cupons", headers=org).json()[0]["usos"] == 0


def test_historico_impede_apagar_evento_e_lote(client, cenario):
    org, evento, tipo, cliente, _ = cenario
    ingresso = _comprar(client, cliente, tipo).json()["ingressos"][0]["id"]
    client.post(f"/ingressos/{ingresso}/cancelar", headers=cliente)
    assert _tipo(client, evento)["quantidade_vendida"] == 0
    client.post(f"/eventos/{evento}/tipos-ingresso", headers=org, json={"nome": "VIP", "preco": "1", "quantidade_total": 1})
    assert client.delete(f"/eventos/{evento}/tipos-ingresso/{tipo}", headers=org).status_code == 409
    assert client.delete(f"/eventos/{evento}", headers=org).status_code == 409


def test_apagar_evento_com_cupom_sem_vendas(client, cenario):
    org, evento, *_ = cenario
    _cupom(client, org, evento)
    assert client.delete(f"/eventos/{evento}", headers=org).status_code == 204


def test_excluir_conta_devolve_as_vagas(client, cenario):
    _, evento, tipo, cliente, _ = cenario
    _comprar(client, cliente, tipo, 3)
    assert _tipo(client, evento)["disponiveis"] == 2
    r = client.request("DELETE", "/auth/eu", headers=cliente, json={"senha": SENHA})
    assert r.status_code < 300, r.text
    assert _tipo(client, evento)["disponiveis"] == 5
