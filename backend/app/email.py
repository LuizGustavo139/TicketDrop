"""Envio de e-mails.

Com SMTP configurado no .env (SMTP_HOST etc.), envia de verdade.
Sem SMTP, o e-mail é mostrado no terminal do backend: bom para testar localmente.
"""
import smtplib
import ssl
from email.message import EmailMessage

from app.config import settings


class FalhaEnvio(Exception):
    """O servidor SMTP recusou ou não respondeu."""


def smtp_configurado() -> bool:
    return bool(settings.smtp_host)


def enviar_email(para: str, assunto: str, texto: str, html: str | None = None) -> None:
    if not smtp_configurado():
        print(f"\n[e-mail para {para}] {assunto}\n{texto}\n", flush=True)
        return

    mensagem = EmailMessage()
    mensagem["From"] = settings.smtp_remetente or settings.smtp_usuario
    mensagem["To"] = para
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
        '<span style="color:#ffd23f">&#9632;</span> Ingressos</div>'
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
