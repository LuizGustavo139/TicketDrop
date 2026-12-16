from conftest import SENHA, auth, cadastrar


def test_cadastro_nao_devolve_senha(client):
    r = cadastrar(client, "Ana", "Ana@Teste.com")
    assert r.status_code == 201
    dados = r.json()
    assert dados["email"] == "ana@teste.com"  # guardado em minúsculas
    assert dados["tipo"] == "cliente"
    assert dados["organizador_status"] is None
    assert "senha" not in dados and "senha_hash" not in dados


def test_email_duplicado_ignora_maiusculas(client):
    cadastrar(client, "Ana", "ana@teste.com")
    r = cadastrar(client, "Outra", "ANA@teste.com")
    assert r.status_code == 409


def test_senha_curta_e_recusada(client):
    r = cadastrar(client, "Ana", "ana@teste.com", senha="1234567")
    assert r.status_code == 422


def test_login_e_meus_dados(client):
    cadastrar(client, "Ana", "ana@teste.com")
    r = client.post("/auth/login", json={"email": "ANA@teste.com", "senha": SENHA})
    assert r.status_code == 200
    eu = client.get("/auth/eu", headers=auth(r.json()["access_token"]))
    assert eu.status_code == 200 and eu.json()["nome"] == "Ana"


def test_mesma_mensagem_para_email_inexistente_e_senha_errada(client):
    cadastrar(client, "Ana", "ana@teste.com")
    senha_errada = client.post("/auth/login", json={"email": "ana@teste.com", "senha": "errada-123"})
    sem_conta = client.post("/auth/login", json={"email": "ninguem@teste.com", "senha": "errada-123"})
    assert senha_errada.status_code == sem_conta.status_code == 401
    assert senha_errada.json() == sem_conta.json()


def test_token_invalido(client):
    assert client.get("/auth/eu", headers=auth("nao-e-um-token")).status_code == 401
    assert client.get("/auth/eu").status_code in (401, 403)
