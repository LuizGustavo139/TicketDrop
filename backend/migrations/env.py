"""Ponto de entrada do Alembic: conecta no banco do DATABASE_URL e roda as migrações."""
from urllib.parse import urlsplit

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import settings
from app.database import Base
import app.models  # noqa: F401  (registra as tabelas no Base.metadata)

# Usado só pelo "alembic revision --autogenerate". Revise sempre o arquivo gerado:
# os CHECKs e índices do banco não estão todos descritos nos models.
target_metadata = Base.metadata


def _destino(url: str) -> str:
    partes = urlsplit(url)
    return f"{partes.hostname}{partes.path}"


def run_migrations_offline() -> None:
    context.configure(url=settings.database_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _rodar(conexao) -> None:
    context.configure(connection=conexao, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Os testes passam uma conexão pronta; no terminal, abrimos uma a partir do .env
    conexao = context.config.attributes.get("connection")
    if conexao is not None:
        _rodar(conexao)
        return
    print(f"Banco de destino: {_destino(settings.database_url)}")
    # Se outra conexão estiver usando a tabela, espera no máximo 20 s e falha com uma
    # mensagem clara ("lock timeout"), em vez de ficar travado até o deploy estourar o tempo.
    engine = create_engine(
        settings.database_url,
        poolclass=pool.NullPool,
        connect_args={"options": "-c lock_timeout=20000"},
    )
    with engine.connect() as conexao:
        _rodar(conexao)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
