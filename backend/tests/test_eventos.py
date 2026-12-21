from datetime import datetime, timedelta

from app.utils import com_fuso
from conftest import data_futura


def novo_evento(client, cab, **extra):
    corpo = {"titulo": "Show", "local": "Arena", "data_hora": data_futura(), **extra}
    return client.post("/eventos", headers=cab, json=corpo)


def test_cliente_nao_cria_evento(client, novo_usuario):
    cliente, _ = novo_usuario("cliente")
    assert novo_evento(client, cliente).status_code == 403


def test_evento_nasce_rascunho(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    r = novo_evento(client, org)
    assert r.status_code == 201 and r.json()["status"] == "rascunho"


def test_data_no_passado_e_recusada(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    ontem = (datetime.now() - timedelta(days=1)).isoformat()
    assert novo_evento(client, org, data_hora=ontem).status_code == 422


def test_rascunho_so_o_dono_ve(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    outro_org, _ = novo_usuario("organizador")
    evento_id = novo_evento(client, org).json()["id"]
    assert client.get(f"/eventos/{evento_id}", headers=org).status_code == 200
    assert client.get(f"/eventos/{evento_id}", headers=outro_org).status_code == 404
    assert client.get(f"/eventos/{evento_id}").status_code == 404
    assert client.get("/eventos").json() == []


def test_publicar_exige_tipo_de_ingresso(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento_id = novo_evento(client, org).json()["id"]
    assert client.patch(f"/eventos/{evento_id}", headers=org, json={"status": "publicado"}).status_code == 409


def test_evento_publicado_aparece_na_lista(client, evento_publicado):
    _, evento = evento_publicado()
    lista = client.get("/eventos").json()
    assert [e["id"] for e in lista] == [evento["id"]]
    assert client.get("/eventos?busca=show").json()[0]["id"] == evento["id"]
    assert client.get("/eventos?busca=inexistente").json() == []


def test_outro_organizador_nao_mexe(client, novo_usuario, evento_publicado):
    _, evento = evento_publicado()
    intruso, _ = novo_usuario("organizador")
    assert client.patch(f"/eventos/{evento['id']}", headers=intruso, json={"titulo": "Hackeado"}).status_code == 403
    assert client.delete(f"/eventos/{evento['id']}", headers=intruso).status_code == 403
    r = client.post(f"/eventos/{evento['id']}/tipos-ingresso", headers=intruso, json={"nome": "X", "preco": "1.00", "quantidade_total": 1})
    assert r.status_code == 403


def test_nao_apaga_evento_com_venda(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado()
    cliente, _ = novo_usuario("cliente")
    tipo_id = evento["tipos_ingresso"][0]["id"]
    client.post("/pedidos", headers=cliente, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": 1}]})
    assert client.delete(f"/eventos/{evento['id']}", headers=org).status_code == 409
    assert client.delete(f"/eventos/{evento['id']}/tipos-ingresso/{tipo_id}", headers=org).status_code == 409


def test_quantidade_nao_fica_abaixo_do_vendido(client, novo_usuario, evento_publicado):
    org, evento = evento_publicado()
    cliente, _ = novo_usuario("cliente")
    tipo_id = evento["tipos_ingresso"][0]["id"]
    client.post("/pedidos", headers=cliente, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": 3}]})
    r = client.patch(f"/eventos/{evento['id']}/tipos-ingresso/{tipo_id}", headers=org, json={"quantidade_total": 2})
    assert r.status_code == 409


def test_publicado_precisa_de_um_tipo(client, evento_publicado):
    org, evento = evento_publicado()
    tipo_id = evento["tipos_ingresso"][0]["id"]
    assert client.delete(f"/eventos/{evento['id']}/tipos-ingresso/{tipo_id}", headers=org).status_code == 409


def test_apagar_evento_sem_venda(client, evento_publicado):
    org, evento = evento_publicado()
    assert client.delete(f"/eventos/{evento['id']}", headers=org).status_code == 204
    assert client.get(f"/eventos/{evento['id']}").status_code == 404


# ------------------------------------------------------------------ edição
def test_editar_campos_do_evento(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento = novo_evento(client, org, descricao="Antiga").json()
    nova_data = data_futura(60)
    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"titulo": "Show Novo", "local": "Teatro", "data_hora": nova_data})
    assert r.status_code == 200
    dados = r.json()
    assert dados["titulo"] == "Show Novo" and dados["local"] == "Teatro" and dados["descricao"] == "Antiga"
    # Compara o instante, não o texto: a API pode responder em UTC ou no horário de Brasília
    assert datetime.fromisoformat(dados["data_hora"]) == com_fuso(datetime.fromisoformat(nova_data))


def test_limpar_descricao(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento = novo_evento(client, org, descricao="Vai sumir").json()
    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"descricao": None})
    assert r.status_code == 200 and r.json()["descricao"] is None


def test_editar_nome_de_evento_que_ja_passou(client, novo_usuario):
    from sqlalchemy import text

    from conftest import engine

    org, _ = novo_usuario("organizador")
    evento = novo_evento(client, org).json()
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET data_hora = now() - interval '1 day'"))
    # Só o nome muda: a regra de "data no futuro" não se aplica
    assert client.patch(f"/eventos/{evento['id']}", headers=org, json={"titulo": "Edição corrigida"}).status_code == 200
    # Mas mudar para outra data no passado continua proibido
    ontem = (datetime.now() - timedelta(days=2)).isoformat()
    assert client.patch(f"/eventos/{evento['id']}", headers=org, json={"data_hora": ontem}).status_code == 422


def test_edicao_invalida(client, novo_usuario):
    org, _ = novo_usuario("organizador")
    evento = novo_evento(client, org).json()
    assert client.patch(f"/eventos/{evento['id']}", headers=org, json={"titulo": "ab"}).status_code == 422
    # Campo obrigatório enviado como null é ignorado (não apaga o título)
    r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"titulo": None})
    assert r.status_code == 200 and r.json()["titulo"] == "Show"


def test_editar_tipo_de_ingresso(client, evento_publicado):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100)])
    tipo = evento["tipos_ingresso"][0]["id"]
    r = client.patch(f"/eventos/{evento['id']}/tipos-ingresso/{tipo}", headers=org, json={"nome": "Pista Premium", "preco": "75.50", "quantidade_total": 150})
    assert r.status_code == 200
    dados = r.json()
    assert dados["nome"] == "Pista Premium" and dados["preco"] == "75.50" and dados["quantidade_total"] == 150 and dados["disponiveis"] == 150


def test_tipo_de_outro_evento_nao_e_encontrado(client, evento_publicado):
    org, evento_a = evento_publicado()
    _, evento_b = evento_publicado(cabecalho=org)
    tipo_b = evento_b["tipos_ingresso"][0]["id"]
    r = client.patch(f"/eventos/{evento_a['id']}/tipos-ingresso/{tipo_b}", headers=org, json={"nome": "X"})
    assert r.status_code == 404
