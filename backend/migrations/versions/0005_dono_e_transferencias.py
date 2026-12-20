"""Dono do ingresso separado de quem comprou, e histórico de transferências.

- ingressos.dono_id: quem tem o ingresso AGORA. Começa como quem comprou e muda
  quando o ingresso é transferido. O pedido continua registrando a compra
  original (data e valor), então os relatórios não mudam.
- transferencias: histórico de quem passou cada ingresso para quem.

Revisão: 0005_dono_e_transferencias
Anterior: 0004_preco_pago
"""
from alembic import op

revision = "0005_dono_e_transferencias"
down_revision = "0004_preco_pago"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ingressos ADD COLUMN dono_id INT REFERENCES usuarios(id)")
    op.execute(
        "UPDATE ingressos SET dono_id = p.usuario_id FROM pedidos p WHERE p.id = ingressos.pedido_id"
    )
    op.execute("ALTER TABLE ingressos ALTER COLUMN dono_id SET NOT NULL")
    op.execute("CREATE INDEX idx_ingressos_dono ON ingressos (dono_id)")

    op.execute(
        """
        CREATE TABLE transferencias (
          id              INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          ingresso_id     INT NOT NULL REFERENCES ingressos(id),
          de_usuario_id   INT NOT NULL REFERENCES usuarios(id),
          para_usuario_id INT NOT NULL REFERENCES usuarios(id),
          criado_em       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    op.execute("CREATE INDEX idx_transferencias_ingresso ON transferencias (ingresso_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS transferencias")
    op.execute("DROP INDEX IF EXISTS idx_ingressos_dono")
    op.execute("ALTER TABLE ingressos DROP COLUMN IF EXISTS dono_id")
