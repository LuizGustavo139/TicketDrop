from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    cors_origins: str = "http://127.0.0.1:5500,http://localhost:5500"
    # Endereço do frontend, usado para montar o link de "esqueci minha senha"
    frontend_url: str = "http://127.0.0.1:5500"

    # Envio de e-mail (código de verificação e "esqueci minha senha").
    # Sem SMTP_HOST, os e-mails aparecem no terminal do backend.
    smtp_host: str = ""
    smtp_porta: int = 587          # 587 (STARTTLS) ou 465 (SSL)
    smtp_usuario: str = ""
    smtp_senha: str = ""
    smtp_remetente: str = ""       # ex.: "TicketDrop <seu.email@gmail.com>"; vazio usa o SMTP_USUARIO
    # API do Brevo (HTTPS). Se preenchida, tem prioridade sobre o SMTP. Necessária no
    # plano gratuito do Render, que bloqueia SMTP. O remetente vem do SMTP_REMETENTE.
    brevo_api_key: str = ""
    # E-mail de contato/suporte. Quando alguém clica em "Responder" num e-mail do
    # sistema, a resposta vai para cá (e não para a conta que envia). Vazio = sem isso.
    email_respostas: str = ""

    # Lê as variáveis do arquivo .env (rode o servidor de dentro da pasta backend/).
    # Na hospedagem não existe .env: os valores vêm das variáveis de ambiente.
    model_config = SettingsConfigDict(env_file=".env")

    @field_validator("database_url")
    @classmethod
    def usar_driver_psycopg(cls, valor: str) -> str:
        """A Render entrega 'postgresql://...'; o SQLAlchemy precisa do driver psycopg."""
        valor = valor.strip()
        for prefixo in ("postgres://", "postgresql://"):
            if valor.startswith(prefixo):
                return "postgresql+psycopg://" + valor[len(prefixo):]
        return valor

    @property
    def lista_cors(self) -> list[str]:
        # Tira espaços e a barra final ("https://site.com/" vira "https://site.com")
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
