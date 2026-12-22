"""Aceite dos termos, exclusão de conta e painel do administrador."""
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.routers import admin as rotas_admin
from app.routers import auth as rotas_auth
from conftest import CODIGOS, SENHA, auth, engine


@pytest.fixture(autouse=True)
def sem_emails(monkeypatch):
    enviados = []
    monkeypatch.setattr(rotas_auth, "avisar_exclusao", lambda *a: enviados.append(("exclusao",) + a))
    monkeypatch.setattr(rotas_admin, "avisar_cancelamento", lambda *a: enviados.append(("cancelamento",) + a))
    return enviados


def comprar(client, cab, tipo_id, qtd=1):
    r = client.post("/pedidos", headers=cab, json={"itens": [{"tipo_ingresso_id": tipo_id, "quantidade": qtd}]})
    assert r.status_code == 201, r.text
    return r.json()["ingressos"]


# ------------------------------------------------------------------- termos
def test_cadastro_exige_aceite_dos_termos(client):
    client.post("/auth/cadastro/codigo", json={"email": "nova@teste.com"})
    corpo = {"nome": "Nova", "email": "nova@teste.com", "senha": SENHA, "codigo": CODIGOS["nova@teste.com"]}
    assert client.post("/auth/cadastro", json=corpo).status_code == 422                         # sem o campo
    r = client.post("/auth/cadastro", json={**corpo, "aceito_termos": False})
    assert r.status_code == 422 and "termos" in r.text
    assert client.post("/auth/cadastro", json={**corpo, "aceito_termos": True}).status_code == 201
    with engine.connect() as c:
        assert c.execute(text("SELECT termos_aceitos_em IS NOT NULL FROM usuarios")).scalar_one()


# --------------------------------------------------------- excluir conta
def test_excluir_conta_apaga_dados_e_cancela_ingressos_futuros(client, novo_usuario, evento_publicado, sem_emails):
    org, evento = evento_publicado(tipos=[("Pista", "50.00", 100)])
    ana, dados = novo_usuario("cliente", nome="Ana")
    comprar(client, ana, evento["tipos_ingresso"][0]["id"], 2)

    r = client.request("DELETE", "/auth/eu", headers=ana, json={"senha": SENHA})
    assert r.status_code == 204
    assert client.get("/auth/eu", headers=ana).status_code == 401                                  # login encerrado
    assert client.post("/auth/login", json={"email": dados["email"], "senha": SENHA}).status_code == 401
    with engine.connect() as c:
        nome, email, ativo = c.execute(text("SELECT nome, email, ativo FROM usuarios WHERE id = :i"), {"i": dados["id"]}).one()
        status = c.execute(text("SELECT status FROM ingressos")).scalars().all()
    assert nome == "Conta excluída" and dados["email"] not in email and ativo is False
    assert status == ["cancelado", "cancelado"]
    assert sem_emails[0][:3] == ("exclusao", dados["email"], "Ana")

    # O relatório do organizador continua funcionando, sem os dados pessoais
    lista = client.get(f"/relatorios/eventos/{evento['id']}/compradores", headers=org).json()
    assert {c["nome"] for c in lista} == {"Conta excluída"}


def test_mesmo_email_pode_criar_conta_nova_depois(client, novo_usuario):
    from conftest import cadastrar

    ana, dados = novo_usuario("cliente")
    client.request("DELETE", "/auth/eu", headers=ana, json={"senha": SENHA})
    assert cadastrar(client, "Ana de novo", dados["email"]).status_code == 201


def test_excluir_conta_com_senha_errada(client, novo_usuario):
    ana, _ = novo_usuario("cliente")
    r = client.request("DELETE", "/auth/eu", headers=ana, json={"senha": "errada-123"})
    assert r.status_code == 400
    assert client.get("/auth/eu", headers=ana).status_code == 200


def test_organizador_com_evento_publicado_nao_exclui(client, evento_publicado):
    org, evento = evento_publicado()
    r = client.request("DELETE", "/auth/eu", headers=org, json={"senha": SENHA})
    assert r.status_code == 409 and "Cancele" in r.json()["detail"]
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    assert client.request("DELETE", "/auth/eu", headers=org, json={"senha": SENHA}).status_code == 204


def test_admin_nao_se_exclui_por_aqui(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    assert client.request("DELETE", "/auth/eu", headers=admin, json={"senha": SENHA}).status_code == 409


# ------------------------------------------------------- painel do admin
def test_resumo(client, novo_usuario, evento_publicado):
    admin, _ = novo_usuario("admin")
    _, evento = evento_publicado(tipos=[("Pista", "40.00", 100)])
    cliente, _ = novo_usuario("cliente")
    comprar(client, cliente, evento["tipos_ingresso"][0]["id"], 3)
    r = client.get("/admin/resumo", headers=admin).json()
    assert r["contas_por_tipo"] == {"cliente": 1, "organizador": 1, "admin": 1}
    assert r["eventos_por_status"]["publicado"] == 1
    assert r["ingressos_vendidos"] == 3 and Decimal(r["receita"]) == Decimal("120.00")
    assert r["novas_contas_7_dias"] == 3


def test_listar_e_buscar_contas(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    novo_usuario("cliente", nome="Beatriz Souza")
    novo_usuario("cliente", nome="Carlos Lima")
    nomes = [u["nome"] for u in client.get("/admin/usuarios", params={"busca": "souza"}, headers=admin).json()]
    assert nomes == ["Beatriz Souza"]
    assert len(client.get("/admin/usuarios", params={"tipo": "cliente"}, headers=admin).json()) == 2


def test_desativar_e_reativar_conta(client, novo_usuario):
    admin, _ = novo_usuario("admin")
    beto, dados = novo_usuario("cliente", nome="Beto")
    r = client.post(f"/admin/usuarios/{dados['id']}/desativar", headers=admin)
    assert r.status_code == 200 and r.json()["ativo"] is False
    assert client.get("/auth/eu", headers=beto).status_code == 401                                 # login aberto cai
    r = client.post("/auth/login", json={"email": dados["email"], "senha": SENHA})
    assert r.status_code == 403 and "desativada" in r.json()["detail"]
    assert client.post(f"/admin/usuarios/{dados['id']}/reativar", headers=admin).json()["ativo"] is True
    assert client.post("/auth/login", json={"email": dados["email"], "senha": SENHA}).status_code == 200


def test_nao_desativa_a_si_mesmo_nem_outro_admin(client, novo_usuario):
    admin, dados_admin = novo_usuario("admin")
    _, outro_admin = novo_usuario("admin")
    assert client.post(f"/admin/usuarios/{dados_admin['id']}/desativar", headers=admin).status_code == 409
    assert client.post(f"/admin/usuarios/{outro_admin['id']}/desativar", headers=admin).status_code == 409
    assert client.post("/admin/usuarios/9999/desativar", headers=admin).status_code == 404


def test_listar_eventos_e_cancelar(client, novo_usuario, evento_publicado, sem_emails):
    admin, _ = novo_usuario("admin")
    _, evento = evento_publicado()
    cliente, dados_cliente = novo_usuario("cliente")
    comprar(client, cliente, evento["tipos_ingresso"][0]["id"], 2)

    lista = client.get("/admin/eventos", headers=admin).json()
    assert lista[0]["id"] == evento["id"] and lista[0]["ingressos_vendidos"] == 2 and lista[0]["organizador"]

    r = client.post(f"/admin/eventos/{evento['id']}/cancelar", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "cancelado"
    assert {i["status"] for i in client.get("/ingressos/meus", headers=cliente).json()} == {"cancelado"}
    assert [e[1] for e in sem_emails if e[0] == "cancelamento"] == [dados_cliente["email"]]
    assert client.post(f"/admin/eventos/{evento['id']}/cancelar", headers=admin).status_code == 409


def test_rotas_novas_so_para_admin(client, novo_usuario):
    for tipo in ("cliente", "organizador"):
        cab, _ = novo_usuario(tipo)
        for rota in ("/admin/resumo", "/admin/usuarios", "/admin/eventos"):
            assert client.get(rota, headers=cab).status_code == 403


@pytest.mark.parametrize("quem_cancela", ["admin", "organizador"])
def test_conta_desativada_nao_recebe_aviso_de_cancelamento(
    client, novo_usuario, evento_publicado, sem_emails, monkeypatch, quem_cancela
):
    from app.routers import eventos as rotas_eventos

    monkeypatch.setattr(rotas_eventos, "avisar_cancelamento", lambda *a: sem_emails.append(("cancelamento",) + a))
    admin, _ = novo_usuario("admin")
    org, evento = evento_publicado()
    tipo = evento["tipos_ingresso"][0]["id"]
    ativa, dados_ativa = novo_usuario("cliente")
    falsa, dados_falsa = novo_usuario("cliente")
    comprar(client, ativa, tipo)
    comprar(client, falsa, tipo, 2)
    assert client.post(f"/admin/usuarios/{dados_falsa['id']}/desativar", headers=admin).status_code == 200

    if quem_cancela == "admin":
        r = client.post(f"/admin/eventos/{evento['id']}/cancelar", headers=admin)
    else:
        r = client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    assert r.status_code == 200, r.text
    assert [e[1] for e in sem_emails] == [dados_ativa["email"]]
    with engine.connect() as c:  # os ingressos das duas contas foram cancelados
        assert c.execute(text("SELECT count(*) FROM ingressos WHERE status = 'cancelado'")).scalar_one() == 3


def test_resumo_separa_situacoes_e_ignora_cancelados(client, novo_usuario, evento_publicado):
    """Evento cancelado sai dos totais, mesmo com ingresso já usado; encerrado continua, separado."""
    admin, _ = novo_usuario("admin")
    org, ativo = evento_publicado(tipos=[("Pista", "40.00", 10)])
    _, cancelado = evento_publicado(tipos=[("VIP", "500.00", 10)], cabecalho=org)
    _, passado = evento_publicado(tipos=[("Geral", "100.00", 10)], cabecalho=org)
    cliente, _ = novo_usuario("cliente")
    comprar(client, cliente, ativo["tipos_ingresso"][0]["id"])
    usado = comprar(client, cliente, cancelado["tipos_ingresso"][0]["id"])[0]
    comprar(client, cliente, passado["tipos_ingresso"][0]["id"])
    client.post("/ingressos/validar", headers=org, json={"codigo_qr": usado["codigo_qr"]})
    client.patch(f"/eventos/{cancelado['id']}", headers=org, json={"status": "cancelado"})
    with engine.begin() as c:
        c.execute(text("UPDATE eventos SET status = 'encerrado', data_hora = now() - interval '2 days' WHERE id = :id"), {"id": passado["id"]})

    r = client.get("/admin/resumo", headers=admin).json()
    assert r["ingressos_vendidos"] == 2 and Decimal(r["receita"]) == Decimal("140.00")
    assert Decimal(r["receita_por_situacao"]["publicado"]) == Decimal("40.00")
    assert Decimal(r["receita_por_situacao"]["encerrado"]) == Decimal("100.00")

    geral = client.get("/relatorios/eventos", headers=org).json()  # os números do painel do organizador
    assert geral["ingressos_vendidos"] == 2 and Decimal(geral["receita"]) == Decimal("140.00")
