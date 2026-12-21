"""Módulo de envio de e-mail: modo terminal e SMTP (com um servidor falso)."""
import io
import json
import smtplib
import urllib.error
import urllib.request

import pytest

from app import email as correio
from app.config import settings
from conftest import ENVIAR_CODIGO_REAL


class SMTPFalso:
    """Imita smtplib.SMTP e guarda o que aconteceu."""

    ultimo = None

    recursos = {}  # o que o servidor anuncia no EHLO (ex.: {"auth": "LOGIN PLAIN"})

    def __init__(self, host, porta, timeout=None, context=None):
        self.host, self.porta, self.chamadas, self.mensagens = host, porta, [], []
        self.esmtp_features = dict(SMTPFalso.recursos)
        SMTPFalso.ultimo = self

    def ehlo_or_helo_if_needed(self):
        pass

    def auth_login(self, desafio=None):
        return ""

    def auth(self, mecanismo, funcao, initial_response_ok=True):
        self.chamadas.append(("auth", mecanismo, self.user, self.password))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self, context=None):
        self.chamadas.append("starttls")

    def login(self, usuario, senha):
        self.chamadas.append(("login", usuario, senha))

    def send_message(self, mensagem):
        self.mensagens.append(mensagem)


@pytest.fixture(autouse=True)
def sem_brevo(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "")


@pytest.fixture
def com_smtp(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.exemplo.com")
    monkeypatch.setattr(settings, "smtp_porta", 587)
    monkeypatch.setattr(settings, "smtp_usuario", "robo@exemplo.com")
    monkeypatch.setattr(settings, "smtp_senha", "senha-app")
    monkeypatch.setattr(settings, "smtp_remetente", "TicketDrop <robo@exemplo.com>")
    monkeypatch.setattr(smtplib, "SMTP", SMTPFalso)
    monkeypatch.setattr(smtplib, "SMTP_SSL", SMTPFalso)
    monkeypatch.setattr(SMTPFalso, "recursos", {})


def test_sem_smtp_mostra_no_terminal(capsys, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    correio.enviar_email("ana@teste.com", "Assunto X", "Corpo do e-mail")
    saida = capsys.readouterr().out
    assert "ana@teste.com" in saida and "Assunto X" in saida and "Corpo do e-mail" in saida


def test_com_smtp_usa_starttls_login_e_envia(com_smtp):
    correio.enviar_email("ana@teste.com", "Olá", "texto", html="<p>html</p>")
    smtp = SMTPFalso.ultimo
    assert (smtp.host, smtp.porta) == ("smtp.exemplo.com", 587)
    assert smtp.chamadas == ["starttls", ("login", "robo@exemplo.com", "senha-app")]
    mensagem = smtp.mensagens[0]
    assert mensagem["To"] == "ana@teste.com" and mensagem["From"] == "TicketDrop <robo@exemplo.com>"
    assert mensagem["Subject"] == "Olá"
    assert mensagem.get_body("html") is not None and mensagem.get_body("plain") is not None


def test_porta_465_usa_ssl_direto(com_smtp, monkeypatch):
    monkeypatch.setattr(settings, "smtp_porta", 465)
    correio.enviar_email("ana@teste.com", "Olá", "texto")
    assert "starttls" not in SMTPFalso.ultimo.chamadas


def test_falha_do_servidor_vira_falha_envio(com_smtp, monkeypatch):
    def recusar(self, mensagem):
        raise smtplib.SMTPRecipientsRefused({"ana@teste.com": (550, b"nao existe")})

    monkeypatch.setattr(SMTPFalso, "send_message", recusar)
    with pytest.raises(correio.FalhaEnvio):
        correio.enviar_email("ana@teste.com", "Olá", "texto")


def test_prefere_auth_login_quando_o_servidor_aceita(com_smtp, monkeypatch):
    monkeypatch.setattr(SMTPFalso, "recursos", {"auth": "LOGIN PLAIN XOAUTH2"})
    correio.enviar_email("ana@teste.com", "Olá", "texto")
    assert SMTPFalso.ultimo.chamadas == ["starttls", ("auth", "LOGIN", "robo@exemplo.com", "senha-app")]
    assert len(SMTPFalso.ultimo.mensagens) == 1


def test_senha_recusada_explica_no_terminal(com_smtp, monkeypatch, capsys):
    def recusar(self, mecanismo, funcao, initial_response_ok=True):
        raise smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

    monkeypatch.setattr(SMTPFalso, "recursos", {"auth": "LOGIN PLAIN"})
    monkeypatch.setattr(SMTPFalso, "auth", recusar)
    with pytest.raises(correio.FalhaEnvio):
        correio.enviar_email("ana@teste.com", "Olá", "texto")
    saida = capsys.readouterr().out
    assert "535" in saida and "senha de app" in saida


def test_email_do_codigo_tem_o_codigo(com_smtp):
    # A função de verdade (os outros testes usam uma versão que só guarda o código)
    ENVIAR_CODIGO_REAL("ana@teste.com", "042137")
    mensagem = SMTPFalso.ultimo.mensagens[0]
    assert "042137" in mensagem["Subject"]
    assert "042137" in mensagem.get_body("plain").get_content()
    assert "042137" in mensagem.get_body("html").get_content()


def test_email_de_redefinicao_tem_o_link(com_smtp, monkeypatch):
    from app.routers.auth import enviar_link_redefinicao

    monkeypatch.setattr(settings, "frontend_url", "https://site.exemplo/")
    enviar_link_redefinicao("ana@teste.com", "Ana <b>", "TOKEN123")
    mensagem = SMTPFalso.ultimo.mensagens[0]
    link = "https://site.exemplo/redefinir-senha.html?token=TOKEN123"
    assert link in mensagem.get_body("plain").get_content()
    html = mensagem.get_body("html").get_content()
    assert link in html and "Ana &lt;b&gt;" in html  # nome escapado no HTML


# ------------------------------------------------------------------ Brevo
class RespostaFalsa:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"messageId": "abc"}'


@pytest.fixture
def com_brevo(monkeypatch):
    """Brevo configurado; guarda os pedidos HTTP em vez de enviá-los."""
    pedidos = []
    monkeypatch.setattr(settings, "brevo_api_key", "chave-brevo")
    monkeypatch.setattr(settings, "smtp_host", "smtp.exemplo.com")  # Brevo tem prioridade
    monkeypatch.setattr(settings, "smtp_remetente", "TicketDrop <robo@exemplo.com>")

    def urlopen_falso(pedido, timeout=None):
        pedidos.append(pedido)
        return RespostaFalsa()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen_falso)
    monkeypatch.setattr(smtplib, "SMTP", lambda *a, **k: pytest.fail("não deveria usar SMTP"))
    return pedidos


def test_brevo_tem_prioridade_e_monta_o_pedido(com_brevo):
    correio.enviar_email("ana@teste.com", "Olá", "texto", html="<p>html</p>")
    pedido = com_brevo[0]
    assert pedido.full_url == correio.URL_BREVO and pedido.get_method() == "POST"
    assert pedido.get_header("Api-key") == "chave-brevo"
    corpo = json.loads(pedido.data)
    assert corpo["sender"] == {"name": "TicketDrop", "email": "robo@exemplo.com"}
    assert corpo["to"] == [{"email": "ana@teste.com"}]
    assert corpo["subject"] == "Olá" and corpo["textContent"] == "texto" and corpo["htmlContent"] == "<p>html</p>"
    assert correio.envio_configurado()


def test_brevo_recusou_vira_falha_envio(com_brevo, monkeypatch, capsys):
    def recusar(pedido, timeout=None):
        raise urllib.error.HTTPError(correio.URL_BREVO, 401, "Unauthorized", {}, io.BytesIO(b'{"message":"Key not found"}'))

    monkeypatch.setattr(urllib.request, "urlopen", recusar)
    with pytest.raises(correio.FalhaEnvio):
        correio.enviar_email("ana@teste.com", "Olá", "texto")
    saida = capsys.readouterr().out
    assert "401" in saida and "BREVO_API_KEY" in saida


def test_brevo_sem_rede_vira_falha_envio(com_brevo, monkeypatch):
    def sem_rede(pedido, timeout=None):
        raise urllib.error.URLError(OSError(101, "Network is unreachable"))

    monkeypatch.setattr(urllib.request, "urlopen", sem_rede)
    with pytest.raises(correio.FalhaEnvio):
        correio.enviar_email("ana@teste.com", "Olá", "texto")


# ------------------------------------------------- "Responder" para o contato
def test_smtp_responder_vai_para_o_contato(com_smtp, monkeypatch):
    monkeypatch.setattr(settings, "email_respostas", "contato@exemplo.com")
    correio.enviar_email("ana@teste.com", "Olá", "texto")
    mensagem = SMTPFalso.ultimo.mensagens[0]
    assert mensagem["Reply-To"] == "contato@exemplo.com"
    assert mensagem["From"] == "TicketDrop <robo@exemplo.com>"  # quem envia continua o mesmo


def test_smtp_sem_contato_nao_tem_reply_to(com_smtp, monkeypatch):
    monkeypatch.setattr(settings, "email_respostas", "")
    correio.enviar_email("ana@teste.com", "Olá", "texto")
    assert SMTPFalso.ultimo.mensagens[0]["Reply-To"] is None


def test_brevo_responder_vai_para_o_contato(com_brevo, monkeypatch):
    monkeypatch.setattr(settings, "email_respostas", "contato@exemplo.com")
    correio.enviar_email("ana@teste.com", "Olá", "texto")
    corpo = json.loads(com_brevo[0].data)
    assert corpo["replyTo"] == {"email": "contato@exemplo.com"}
    assert corpo["sender"]["email"] == "robo@exemplo.com"
