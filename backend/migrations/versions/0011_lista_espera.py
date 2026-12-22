"""Lista de espera de eventos esgotados.

Quem entra na lista recebe um e-mail quando abre uma vaga (cancelamento,
mais ingressos ou um tipo novo). avisado_em guarda quando o aviso saiu.

Revisão: 0011_lista_espera
Anterior: 0010_limite_e_convidados
"""
from alembic import op

revision = "0011_lista_espera"
down_revision = "0010_limite_e_convidados"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE lista_espera (
          id          INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          evento_id   INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
          usuario_id  INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
          criado_em   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
          avisado_em  TIMESTAMPTZ,
          CONSTRAINT lista_espera_evento_usuario_key UNIQUE (evento_id, usuario_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS lista_espera")
