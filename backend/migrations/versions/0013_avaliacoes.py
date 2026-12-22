"""Avaliação dos eventos por quem entrou.

Uma avaliação por conta e por evento: nota de 1 a 5 e comentário opcional.

Revisão: 0013_avaliacoes
Anterior: 0012_organizador_sem_aprovacao
"""
from alembic import op

revision = "0013_avaliacoes"
down_revision = "0012_organizador_sem_aprovacao"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE avaliacoes (
          id             INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          evento_id      INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
          usuario_id     INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
          nota           SMALLINT NOT NULL CONSTRAINT avaliacoes_nota_check CHECK (nota BETWEEN 1 AND 5),
          comentario     VARCHAR(500),
          criado_em      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
          atualizado_em  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
          CONSTRAINT avaliacoes_evento_usuario_key UNIQUE (evento_id, usuario_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS avaliacoes")
