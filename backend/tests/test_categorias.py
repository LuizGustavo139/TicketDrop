"""Categorias e filtros da lista pública de eventos."""
from datetime import date, datetime, timedelta

from conftest import data_futura


def criar_publicado(client, org, titulo, local="Arena", categoria=None, quando=None):
    corpo = {"titulo": titulo, "local": local, "data_hora": quando or data_futura(), "categoria": categoria}
    r = client.post("/eventos", headers=org, json=corpo)
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    client.post(f"/eventos/{eid}/tipos-ingresso", headers=org, json={"nome": "Pista", "preco": "10.00", "quantidade_total": 10})
    assert client.patch(f"/eventos/{eid}", headers=org, json={"status": "publicado"}).status_code == 200
    return r.json()


def titulos(client, **filtros):
    return sorted(e["titulo"] for e in client.get("/eventos", params=filtros).json())


def test_lista_de_categorias(client):
    r = client.get("/eventos/categorias")
    assert r.status_code == 200
    valores = [c["valor"] for c in r.json()]
    assert valores[0] == "show" and "outro" in valores
    assert all(c["nome"] for c in r.json())


def test_criar_com_categoria_e_filtrar(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    criar_publicado(client, org, "Rock na Praia", categoria="show")
    criar_publicado(client, org, "Hamlet", categoria="teatro")
    criar_publicado(client, org, "Sem categoria")
    assert titulos(client, categoria="show") == ["Rock na Praia"]
    assert titulos(client, categoria="teatro") == ["Hamlet"]
    assert titulos(client) == ["Hamlet", "Rock na Praia", "Sem categoria"]
    assert client.get("/eventos", params={"categoria": "invalida"}).status_code == 422


def test_categoria_invalida_ao_criar(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    r = client.post("/eventos", headers=org, json={"titulo": "X Show", "local": "Arena", "data_hora": data_futura(), "categoria": "rave"})
    assert r.status_code == 422


def test_trocar_e_tirar_categoria(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento = criar_publicado(client, org, "Evento", categoria="show")
    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"categoria": "festa"})
    assert r.json()["categoria"] == "festa"
    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"categoria": None})
    assert r.json()["categoria"] is None


def test_busca_pelo_nome_ou_pelo_local(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    criar_publicado(client, org, "Festival de Jazz", local="Teatro Municipal, Recife")
    criar_publicado(client, org, "Show de Rock", local="Arena, São Paulo")
    assert titulos(client, busca="recife") == ["Festival de Jazz"]
    assert titulos(client, busca="rock") == ["Show de Rock"]
    assert titulos(client, busca="paulo") == ["Show de Rock"]


def test_filtro_por_periodo_no_horario_de_brasilia(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    dia = date.today() + timedelta(days=10)
    criar_publicado(client, org, "Cedo", quando=f"{dia}T00:30:00")
    criar_publicado(client, org, "Tarde da noite", quando=f"{dia}T23:30:00")   # ainda é "dia" em Brasília
    criar_publicado(client, org, "Dia seguinte", quando=f"{dia + timedelta(days=1)}T09:00:00")
    criar_publicado(client, org, "Semana que vem", quando=f"{dia + timedelta(days=8)}T20:00:00")

    assert titulos(client, de=str(dia), ate=str(dia)) == ["Cedo", "Tarde da noite"]
    assert titulos(client, de=str(dia), ate=str(dia + timedelta(days=1))) == ["Cedo", "Dia seguinte", "Tarde da noite"]
    assert titulos(client, de=str(dia + timedelta(days=2))) == ["Semana que vem"]
    assert titulos(client, ate=str(dia - timedelta(days=1))) == []


def test_filtros_combinados(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    dia = date.today() + timedelta(days=5)
    criar_publicado(client, org, "Show A", local="Recife", categoria="show", quando=f"{dia}T20:00:00")
    criar_publicado(client, org, "Show B", local="Recife", categoria="show", quando=f"{dia + timedelta(days=20)}T20:00:00")
    criar_publicado(client, org, "Peça C", local="Recife", categoria="teatro", quando=f"{dia}T20:00:00")
    assert titulos(client, categoria="show", busca="recife", de=str(dia), ate=str(dia + timedelta(days=3))) == ["Show A"]


def test_categoria_aparece_nos_detalhes(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento = criar_publicado(client, org, "Curso de Python", categoria="curso")
    assert client.get(f"/eventos/{evento['id']}").json()["categoria"] == "curso"
    assert client.get("/eventos/meus", headers=org).json()[0]["categoria"] == "curso"
    assert isinstance(datetime.fromisoformat(client.get(f"/eventos/{evento['id']}").json()["data_hora"]), datetime)
