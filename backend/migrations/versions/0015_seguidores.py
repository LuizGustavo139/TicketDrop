"""Seguir organizadores: aviso por e-mail quando eles publicam um evento novo.

- seguidores: quem segue cada organizador
- eventos.seguidores_avisados_em: quando os seguidores foram avisados da publicação.
  Eventos que já tinham sido publicados ficam marcados, para não gerar avisos antigos.

Revisão: 0015_seguidores
Anterior: 0014_junta_0013
"""
from alembic import op

revision = "0015_seguidores"
down_revision = "0014_junta_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE seguidores (
          id              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          organizador_id  INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
          usuario_id      INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
          criado_em       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
          CONSTRAINT seguidores_organizador_usuario_key UNIQUE (organizador_id, usuario_id),
          CONSTRAINT seguidores_nao_segue_a_si_check CHECK (organizador_id <> usuario_id)
        )
        """
    )
    op.execute("CREATE INDEX idx_seguidores_usuario ON seguidores (usuario_id)")
    op.execute("ALTER TABLE eventos ADD COLUMN seguidores_avisados_em TIMESTAMPTZ")
    op.execute("UPDATE eventos SET seguidores_avisados_em = criado_em WHERE status <> 'rascunho'")


def downgrade() -> None:
    op.execute("ALTER TABLE eventos DROP COLUMN IF EXISTS seguidores_avisados_em")
    op.execute("DROP TABLE IF EXISTS seguidores")
