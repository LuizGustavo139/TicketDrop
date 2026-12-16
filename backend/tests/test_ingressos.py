"""Validação do QR Code na entrada."""
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture
def ingresso(client, novo_usuario, evento_publicado):
    """Um ingresso comprado. Devolve (cabeçalho do organizador, evento, ingresso)."""
    org, evento = evento_publicado()
    cliente, _ = novo_usuario("cliente")
    tipo = evento["tipos_ingresso"][0]["id"]
    pedido = client.post("/pedidos", headers=cliente, json={"itens": [{"tipo_ingresso_id": tipo, "quantidade": 1}]}).json()
    return org, evento, pedido["ingressos"][0]


def validar(client, cab, codigo):
    return client.post("/ingressos/validar", headers=cab, json={"codigo_qr": str(codigo)})


def test_valida_uma_vez_so(client, ingresso):
    org, _, ing = ingresso
    r = validar(client, org, ing["codigo_qr"])
    assert r.status_code == 200
    assert r.json()["ingresso"]["status"] == "usado" and r.json()["ingresso"]["usado_em"]
    segunda = validar(client, org, ing["codigo_qr"])
    assert segunda.status_code == 409 and "já utilizado" in segunda.json()["detail"]


def test_qr_inexistente(client, ingresso):
    org, _, _ = ingresso
    assert validar(client, org, uuid.uuid4()).status_code == 404


def test_outro_organizador_nao_valida(client, novo_usuario, ingresso):
    _, _, ing = ingresso
    outro, _ = novo_usuario("organizador")
    assert validar(client, outro, ing["codigo_qr"]).status_code == 403


def test_cliente_nao_valida(client, novo_usuario, ingresso):
    _, _, ing = ingresso
    cliente, _ = novo_usuario("cliente")
    assert validar(client, cliente, ing["codigo_qr"]).status_code == 403


def test_evento_cancelado_nao_libera_entrada(client, ingresso):
    org, evento, ing = ingresso
    client.patch(f"/eventos/{evento['id']}", headers=org, json={"status": "cancelado"})
    r = validar(client, org, ing["codigo_qr"])
    assert r.status_code == 409 and "cancelado" in r.json()["detail"]


def test_leituras_ao_mesmo_tempo_liberam_uma_vez(client, ingresso):
    org, _, ing = ingresso
    with ThreadPoolExecutor(max_workers=6) as pool:
        codigos = list(pool.map(lambda _: validar(client, org, ing["codigo_qr"]).status_code, range(6)))
    assert codigos.count(200) == 1 and codigos.count(409) == 5
