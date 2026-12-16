"""Guarda em cada ingresso o preço pago na compra.

Antes, o relatório calculava a receita com o preço ATUAL do tipo de ingresso:
se o organizador mudasse o preço depois de vender, a receita mudava junto.

Ingressos que já existiam recebem o preço atual do seu tipo (é a melhor
informação disponível para eles). Daqui para frente, o preço é gravado na compra.

Revisão: 0004_preco_pago
Anterior: 0003_verificacao_email
"""
from alembic import op

revision = "0004_preco_pago"
down_revision = "0003_verificacao_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ingressos ADD COLUMN preco_pago NUMERIC(10,2)")
    op.execute(
        "UPDATE ingressos SET preco_pago = t.preco "
        "FROM tipos_ingresso t WHERE t.id = ingressos.tipo_ingresso_id"
    )
    op.execute("ALTER TABLE ingressos ALTER COLUMN preco_pago SET NOT NULL")
    op.execute(
        "ALTER TABLE ingressos ADD CONSTRAINT ingressos_preco_pago_check CHECK (preco_pago >= 0)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE ingressos DROP COLUMN IF EXISTS preco_pago")
