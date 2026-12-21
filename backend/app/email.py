"""Envio de e-mails.

Remetente (SMTP_REMETENTE): a conta que ENVIA. Respostas (EMAIL_RESPOSTAS): o
e-mail de contato, para onde vai o "Responder" de quem recebe.

Usa a primeira opção de envio configurada:

1. BREVO_API_KEY: API do Brevo, por HTTPS. Funciona no plano gratuito do Render,
   que bloqueia as portas de SMTP (25, 465 e 587).
2. SMTP_HOST: servidor SMTP (ex.: Gmail com senha de app). Bom no computador local.
3. Nenhuma: o e-mail é mostrado no terminal do backend (para testes).
"""
import json
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import parseaddr

from app.config import settings

URL_BREVO = "https://api.brevo.com/v3/smtp/email"


class FalhaEnvio(Exception):
    """O serviço de e-mail recusou ou não respondeu."""


def envio_configurado() -> bool:
    """Há algum jeito de enviar de verdade? (senão, vai para o terminal)"""
    return bool(settings.brevo_api_key or settings.smtp_host)


def enviar_email(para: str, assunto: str, texto: str, html: str | None = None) -> None:
    if settings.brevo_api_key:
        _enviar_brevo(para, assunto, texto, html)
    elif settings.smtp_host:
        _enviar_smtp(para, assunto, texto, html)
    else:
        print(f"\n[e-mail para {para}] {assunto}\n{texto}\n", flush=True)


def _remetente() -> tuple[str, str]:
    """(nome, e-mail) a partir de SMTP_REMETENTE, ex.: "TicketDrop <eu@gmail.com>"."""
    nome, endereco = parseaddr(settings.smtp_remetente or settings.smtp_usuario)
    return nome or "TicketDrop", endereco


def _enviar_brevo(para: str, assunto: str, texto: str, html: str | None) -> None:
    nome, endereco = _remetente()
    corpo = {
        "sender": {"name": nome, "email": endereco},
        "to": [{"email": para}],
        "subject": assunto,
        "textContent": texto,
    }
    if html:
        corpo["htmlContent"] = html
    if settings.email_respostas:  # "Responder" vai para o e-mail de contato
        corpo["replyTo"] = {"email": settings.email_respostas}
    pedido = urllib.request.Request(
        URL_BREVO,
        data=json.dumps(corpo).encode("utf-8"),
        method="POST",
        headers={"api-key": settings.brevo_api_key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=15) as resposta:
            resposta.read()
    except urllib.error.HTTPError as erro:
        detalhe = erro.read().decode("utf-8", errors="replace")[:300]
        dica = ""
        if erro.code == 401:
            dica = " Confira a BREVO_API_KEY."
        elif "sender" in detalhe.lower():
            dica = f" Cadastre e confirme o remetente {endereco} no Brevo (Senders, Domains & Dedicated IPs)."
        print(f"[e-mail] Falha ao enviar para {para} pelo Brevo ({erro.code}): {detalhe}{dica}", flush=True)
        raise FalhaEnvio(detalhe) from erro
    except (urllib.error.URLError, OSError) as erro:
        print(f"[e-mail] Falha ao enviar para {para} pelo Brevo: {erro}", flush=True)
        raise FalhaEnvio(str(erro)) from erro


def _enviar_smtp(para: str, assunto: str, texto: str, html: str | None) -> None:
    mensagem = EmailMessage()
    mensagem["From"] = settings.smtp_remetente or settings.smtp_usuario
    mensagem["To"] = para
    if settings.email_respostas:  # "Responder" vai para o e-mail de contato
        mensagem["Reply-To"] = settings.email_respostas
    mensagem["Subject"] = assunto
    mensagem.set_content(texto)
    if html:
        mensagem.add_alternative(html, subtype="html")

    contexto = ssl.create_default_context()
    try:
        if settings.smtp_porta == 465:  # SSL direto
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_porta, timeout=15, context=contexto) as smtp:
                _autenticar_e_enviar(smtp, mensagem)
        else:  # 587: conexão comum que vira segura com STARTTLS
            with smtplib.SMTP(settings.smtp_host, settings.smtp_porta, timeout=15) as smtp:
                smtp.starttls(context=contexto)
                _autenticar_e_enviar(smtp, mensagem)
    except smtplib.SMTPAuthenticationError as erro:
        print(
            f"[e-mail] Falha ao enviar para {para}: o servidor recusou SMTP_USUARIO/SMTP_SENHA "
            f"({erro.smtp_code}). No Gmail, use uma senha de app da MESMA conta do SMTP_USUARIO "
            "(myaccount.google.com/apppasswords), sem espaços.",
            flush=True,
        )
        raise FalhaEnvio(str(erro)) from erro
    except (smtplib.SMTPException, OSError) as erro:
        print(f"[e-mail] Falha ao enviar para {para}: {erro}", flush=True)
        raise FalhaEnvio(str(erro)) from erro


def _autenticar_e_enviar(smtp: smtplib.SMTP, mensagem: EmailMessage) -> None:
    if settings.smtp_usuario:
        _login(smtp)
    smtp.send_message(mensagem)


def _login(smtp: smtplib.SMTP) -> None:
    """Prefere AUTH LOGIN quando o servidor aceita.

    Com senha errada, o Gmail responde ao AUTH LOGIN com um erro claro (535),
    mas no AUTH PLAIN (o padrão do smtplib) ele só derruba a conexão, e a
    mensagem fica um "Connection unexpectedly closed" que não ajuda em nada.
    """
    smtp.ehlo_or_helo_if_needed()
    if "LOGIN" in smtp.esmtp_features.get("auth", "").upper().split():
        smtp.user, smtp.password = settings.smtp_usuario, settings.smtp_senha
        smtp.auth("LOGIN", smtp.auth_login, initial_response_ok=False)
    else:
        smtp.login(settings.smtp_usuario, settings.smtp_senha)


def html_simples(titulo: str, antes: list[str], destaque: str = "", depois: list[str] = ()) -> str:
    """Corpo HTML básico, no visual do site. Os textos já devem vir escapados.

    destaque: HTML que aparece em evidência entre os parágrafos (ex.: o código).
    """
    def paragrafos(lista):
        return "".join(
            f'<p style="margin:0 0 14px;color:#5b647f;font-size:15px;line-height:1.5">{p}</p>' for p in lista
        )

    return (
        '<div style="background:#e9edf3;padding:28px 12px;font-family:Arial,sans-serif">'
        '<div style="max-width:460px;margin:auto;background:#fff;border-radius:16px;overflow:hidden">'
        '<div style="background:#1a2040;color:#fff;padding:20px 24px;font:700 20px Arial,sans-serif">'
        '<span style="color:#ffd23f">&#9632;</span> TicketDrop</div>'
        f'<div style="padding:24px"><h1 style="margin:0 0 14px;font-size:22px;color:#1a2040">{titulo}</h1>'
        f"{paragrafos(antes)}{destaque}{paragrafos(depois)}</div></div></div>"
    )


def bloco_codigo(codigo: str) -> str:
    return (
        '<div style="margin:6px 0 20px;padding:16px;border-radius:12px;background:#fff8dc;'
        f'font:700 30px/1 monospace;letter-spacing:8px;text-align:center;color:#1a2040">{codigo}</div>'
    )


def bloco_botao(link: str, texto: str) -> str:
    return (
        f'<p style="margin:6px 0 20px;text-align:center"><a href="{link}" style="display:inline-block;'
        'padding:13px 24px;border-radius:10px;background:#2b44ff;color:#fff;font-weight:700;'
        f'text-decoration:none">{texto}</a></p>'
    )
