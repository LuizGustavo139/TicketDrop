"""Lista de espera de eventos esgotados."""
import pytest
from sqlalchemy import text

from app import vendas
from conftest import SENHA, engine


@pytest.fixture
def avisos(monkeypatch):
    enviados = []
    monkeypatch.setattr(vendas, "enviar_aviso_vaga", lambda *a: enviados.append(a))
    return enviados


@pytest.fixture
def esgotado(client, evento_publicado, novo_usuario):
    """Evento com 2 vagas, as duas compradas pela Carla."""
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 2)])
    tipo = evento["tipos_ingresso"][0]["id"]
    carla, _ = novo_usuario("cliente", nome="Carla")
    r = client.post("/pedidos", headers=carla, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 2}]})
    assert r.status_code == 201
    return org, evento["id"], tipo, carla, r.json()["ingressos"]


def url(evento_id):
    return f"/eventos/{evento_id}/lista-espera"


def test_entrar_sair_e_situacao(client, esgotado, novo_usuario):
    _, evento, *_ = esgotado
    ana, _ = novo_usuario("cliente")
    assert client.get(url(evento)).status_code == 401
    assert client.get(url(evento), headers=ana).json() == {"na_lista": False}
    assert client.post(url(evento), headers=ana).json() == {"na_lista": True}
    assert client.post(url(evento), headers=ana).status_code == 201  # entrar de novo não duplica
    assert client.get(url(evento), headers=ana).json() == {"na_lista": True}
    assert client.delete(url(evento), headers=ana).status_code == 204
    assert client.get(url(evento), headers=ana).json() == {"na_lista": False}


def test_so_entra_quando_esgotado(client, evento_publicado, novo_usuario, esgotado):
    _, evento = evento_publicado(tipos=[("Pista", "50.00", 5)])
    ana, _ = novo_usuario("cliente")
    r = client.post(url(evento["id"]), headers=ana)
    assert r.status_code == 409 and "à venda" in r.json()["detail"]
    _, esgotado_id, *_ = esgotado
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET data_hora = now() - interval '1 hour' WHERE id = :id"), {"id": esgotado_id})
    assert client.post(url(esgotado_id), headers=ana).status_code == 409  # já aconteceu
    assert client.post(url(99999), headers=ana).status_code == 404


def test_cancelamento_avisa_quem_espera(client, esgotado, novo_usuario, avisos):
    org, evento, _, carla, ingressos = esgotado
    ana, dados_ana = novo_usuario("cliente", nome="Ana")
    bia, dados_bia = novo_usuario("cliente", nome="Bia")
    client.post(url(evento), headers=ana)
    client.post(url(evento), headers=bia)
    assert client.get(f"/relatorios/eventos/{evento}", headers=org).json()["evento"]["lista_espera"] == 2

    assert client.post(f"/ingressos/{ingressos[0]['id']}/cancelar", headers=carla).status_code == 200
    assert sorted(a[0] for a in avisos) == sorted([dados_ana["email"], dados_bia["email"]])
    assert avisos[0][4] == evento
    assert client.get(url(evento), headers=ana).json() == {"na_lista": False}  # avisada: saiu da espera
    assert client.get(f"/relatorios/eventos/{evento}", headers=org).json()["evento"]["lista_espera"] == 0

    # Esgotou de novo: quem voltar para a lista é avisado outra vez
    client.post("/pedidos", headers=bia, json={"itens": [{"tipo_ingresso_id": esgotado[2], "quantidade": 1}]})
    client.post(url(evento), headers=ana)
    avisos.clear()
    client.post(f"/ingressos/{ingressos[1]['id']}/cancelar", headers=carla)
    assert [a[0] for a in avisos] == [dados_ana["email"]]


def test_mais_ingressos_ou_tipo_novo_avisam(client, esgotado, novo_usuario, avisos):
    org, evento, tipo, *_ = esgotado
    ana, dados_ana = novo_usuario("cliente")
    client.post(url(evento), headers=ana)
    # Mudar só o nome não abre vaga
    client.patch(f"/eventos/{evento}/tipos-ingresso/{tipo}", headers=org, json={"nome": "Pista Premium"})
    assert avisos == []
    client.patch(f"/eventos/{evento}/tipos-ingresso/{tipo}", headers=org, json={"quantidade_total": 3})
    assert [a[0] for a in avisos] == [dados_ana["email"]]

    avisos.clear()
    client.post(url(evento), headers=novo_usuario("cliente")[0])  # 409: tem vaga agora
    assert avisos == []


def test_tipo_novo_avisa_e_lote_futuro_nao(client, esgotado, novo_usuario, avisos):
    org, evento, *_ = esgotado
    ana, dados_ana = novo_usuario("cliente")
    client.post(url(evento), headers=ana)
    from datetime import datetime, timedelta, timezone
    depois = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    corpo = {"nome": "2º lote", "preco": "70", "quantidade_total": 10}
    client.post(f"/eventos/{evento}/tipos-ingresso", headers=org, json={**corpo, "vendas_inicio": depois})
    assert avisos == []  # ainda não dá para comprar
    client.post(f"/eventos/{evento}/tipos-ingresso", headers=org, json={**corpo, "nome": "Extra"})
    assert [a[0] for a in avisos] == [dados_ana["email"]]


def test_evento_cancelado_e_conta_excluida(client, esgotado, novo_usuario, avisos):
    org, evento, tipo, carla, _ = esgotado
    ana, _ = novo_usuario("cliente")
    client.post(url(evento), headers=ana)
    # A Carla exclui a conta: os ingressos dela voltam e a Ana é avisada
    assert client.request("DELETE", "/auth/eu", headers=carla, json={"senha": SENHA}).status_code < 300
    assert len(avisos) == 1

    # Quem exclui a conta sai da lista
    bia, _ = novo_usuario("cliente")
    with engine.begin() as c:
        c.execute(text("UPDATE tipos_ingresso SET quantidade_vendida = quantidade_total"))
    client.post(url(evento), headers=bia)
    client.request("DELETE", "/auth/eu", headers=bia, json={"senha": SENHA})
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM lista_espera WHERE avisado_em IS NULL")).scalar_one() == 0

    # Evento cancelado não avisa ninguém
    avisos.clear()
    client.patch(f"/eventos/{evento}", headers=org, json={"status": "cancelado"})
    assert avisos == []
