"""Imagem de capa dos eventos.

A imagem fica numa tabela separada (capas_evento), para a lista de eventos não
carregar os bytes à toa. Em eventos fica só a data da última troca, usada para
saber se há capa e para o navegador buscar a versão nova quando ela muda.

Fica no banco (e não em arquivo) porque o disco do Render gratuito é apagado
a cada deploy.

Revisão: 0006_capa_evento
Anterior: 0005_dono_e_transferencias
"""
from alembic import op

revision = "0006_capa_evento"
down_revision = "0005_dono_e_transferencias"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE eventos ADD COLUMN capa_atualizada_em TIMESTAMPTZ")
    op.execute(
        """
        CREATE TABLE capas_evento (
          evento_id  INT PRIMARY KEY REFERENCES eventos(id) ON DELETE CASCADE,
          tipo       VARCHAR(20) NOT NULL
                     CHECK (tipo IN ('image/jpeg', 'image/png', 'image/webp')),
          conteudo   BYTEA NOT NULL
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS capas_evento")
    op.execute("ALTER TABLE eventos DROP COLUMN IF EXISTS capa_atualizada_em")
