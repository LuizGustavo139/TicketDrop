"""Seguir organizadores e aviso de evento novo."""
import pytest

from app.routers import organizadores as rotas
from conftest import SENHA, data_futura


@pytest.fixture
def avisos(monkeypatch):
    enviados = []
    monkeypatch.setattr(rotas, "avisar_evento_novo", lambda *a: enviados.append(a))
    return enviados


@pytest.fixture
def org(novo_usuario):
    cab, dados = novo_usuario("organizador", nome="Olga Eventos")
    return cab, dados["id"]


def url(org_id):
    return f"/organizadores/{org_id}/seguir"


def criar_rascunho(client, cab, titulo="Show Novo"):
    r = client.post("/eventos", headers=cab, json={"titulo": titulo, "local": "Arena", "data_hora": data_futura()})
    evento = r.json()["id"]
    client.post(f"/eventos/{evento}/tipos-ingresso", headers=cab, json={"nome": "Pista", "preco": "10", "quantidade_total": 5})
    return evento


def publicar(client, cab, evento, status="publicado"):
    return client.patch(f"/eventos/{evento}", headers=cab, json={"status": status})


def test_seguir_e_deixar_de_seguir(client, org, novo_usuario):
    _, org_id = org
    ana, _ = novo_usuario("cliente")
    assert client.post(url(org_id)).status_code == 401
    assert client.get(f"/organizadores/{org_id}", headers=ana).json()["seguindo"] is False
    assert client.post(url(org_id), headers=ana).json() == {"seguindo": True, "seguidores": 1}
    assert client.post(url(org_id), headers=ana).json() == {"seguindo": True, "seguidores": 1}  # não duplica
    pagina = client.get(f"/organizadores/{org_id}", headers=ana).json()
    assert (pagina["seguindo"], pagina["seguidores"]) == (True, 1)
    assert client.get(f"/organizadores/{org_id}").json()["seguindo"] is False  # sem login
    assert client.delete(url(org_id), headers=ana).json() == {"seguindo": False, "seguidores": 0}


def test_nao_segue_a_si_mesmo_nem_quem_nao_organiza(client, org, novo_usuario):
    cab, org_id = org
    assert client.post(url(org_id), headers=cab).status_code == 409
    ana, dados_ana = novo_usuario("cliente")
    assert client.post(url(dados_ana["id"]), headers=cab).status_code == 404
    assert client.post(url(99999), headers=ana).status_code == 404


def test_publicar_avisa_os_seguidores_uma_vez(client, org, novo_usuario, avisos):
    cab, org_id = org
    ana, dados_ana = novo_usuario("cliente", nome="Ana")
    bia, dados_bia = novo_usuario("cliente", nome="Bia")
    client.post(url(org_id), headers=ana)
    client.post(url(org_id), headers=bia)
    evento = criar_rascunho(client, cab)
    assert avisos == []  # rascunho não avisa

    assert publicar(client, cab, evento).status_code == 200
    assert sorted(a[0] for a in avisos) == sorted([dados_ana["email"], dados_bia["email"]])
    assert avisos[0][2:5] == ("Olga Eventos", org_id, "Show Novo")

    avisos.clear()  # voltar a rascunho e publicar de novo não avisa outra vez
    publicar(client, cab, evento, "rascunho")
    publicar(client, cab, evento)
    client.patch(f"/eventos/{evento}", headers=cab, json={"titulo": "Show Novo 2"})
    assert avisos == []


def test_conta_desativada_nao_recebe_nem_conta(client, org, novo_usuario, avisos):
    cab, org_id = org
    admin, _ = novo_usuario("admin")
    ana, dados_ana = novo_usuario("cliente")
    client.post(url(org_id), headers=ana)
    client.post(f"/admin/usuarios/{dados_ana['id']}/desativar", headers=admin)
    assert client.get(f"/organizadores/{org_id}").json()["seguidores"] == 0
    publicar(client, cab, criar_rascunho(client, cab))
    assert avisos == []


def test_excluir_conta_para_de_seguir(client, org, novo_usuario):
    _, org_id = org
    ana, _ = novo_usuario("cliente")
    client.post(url(org_id), headers=ana)
    assert client.request("DELETE", "/auth/eu", headers=ana, json={"senha": SENHA}).status_code < 300
    assert client.get(f"/organizadores/{org_id}").json()["seguidores"] == 0


def test_conteudo_do_email(monkeypatch):
    from app import email as correio

    enviados = []
    monkeypatch.setattr(correio, "enviar_email", lambda **k: enviados.append(k))
    rotas.avisar_evento_novo("ana@teste.com", "Ana", "Olga <Eventos>", 3, "Show", "10/01/2027 às 20:00", "Arena", 7)
    e = enviados[0]
    assert e["para"] == "ana@teste.com" and "Olga <Eventos> publicou" in e["assunto"]
    assert "evento.html?id=7" in e["texto"] and "organizador.html?id=3" in e["texto"]
    assert "Olga &lt;Eventos&gt;" in e["html"]  # nome escapado no HTML
