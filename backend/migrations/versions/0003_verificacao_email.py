"""Verificação de e-mail: código enviado antes de criar a conta.

Revisão: 0003_verificacao_email
Anterior: 0002_seguranca
"""
from alembic import op

revision = "0003_verificacao_email"
down_revision = "0002_seguranca"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE verificacoes_email (
          id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          email        VARCHAR(150) NOT NULL,
          codigo_hash  CHAR(64) NOT NULL,
          tentativas   INT NOT NULL DEFAULT 0,
          expira_em    TIMESTAMPTZ NOT NULL,
          usado_em     TIMESTAMPTZ,
          criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    op.execute("CREATE INDEX idx_verificacoes_email ON verificacoes_email (email, criado_em)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS verificacoes_email")
