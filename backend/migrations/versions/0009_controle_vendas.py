"""Controle de vendas: período de venda por ingresso e cupons de desconto.

- tipos_ingresso.vendas_inicio / vendas_fim: quando o lote abre e fecha (nulo = sem limite)
- cupons: códigos de desconto de cada evento
- pedidos.cupom_id / desconto: qual cupom foi usado e quanto ele descontou

Revisão: 0009_controle_vendas
Anterior: 0008_conta_ativa_termos
"""
from alembic import op

revision = "0009_controle_vendas"
down_revision = "0008_conta_ativa_termos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tipos_ingresso ADD COLUMN vendas_inicio TIMESTAMPTZ")
    op.execute("ALTER TABLE tipos_ingresso ADD COLUMN vendas_fim TIMESTAMPTZ")
    op.execute(
        "ALTER TABLE tipos_ingresso ADD CONSTRAINT tipos_ingresso_periodo_check "
        "CHECK (vendas_fim > vendas_inicio)"
    )
    op.execute(
        """
        CREATE TABLE cupons (
          id           INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
          evento_id    INT NOT NULL REFERENCES eventos(id) ON DELETE CASCADE,
          codigo       VARCHAR(30) NOT NULL,
          tipo         VARCHAR(20) NOT NULL
                       CONSTRAINT cupons_tipo_check CHECK (tipo IN ('percentual', 'valor')),
          valor        NUMERIC(10,2) NOT NULL,
          limite_usos  INT CONSTRAINT cupons_limite_check CHECK (limite_usos > 0),
          usos         INT NOT NULL DEFAULT 0 CONSTRAINT cupons_usos_check CHECK (usos >= 0),
          valido_ate   TIMESTAMPTZ,
          ativo        BOOLEAN NOT NULL DEFAULT TRUE,
          criado_em    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
          CONSTRAINT cupons_evento_codigo_key UNIQUE (evento_id, codigo),
          CONSTRAINT cupons_valor_check
            CHECK (valor > 0 AND (tipo <> 'percentual' OR valor <= 100))
        )
        """
    )
    op.execute("ALTER TABLE pedidos ADD COLUMN cupom_id INT REFERENCES cupons(id)")
    op.execute("ALTER TABLE pedidos ADD COLUMN desconto NUMERIC(10,2) NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE pedidos ADD CONSTRAINT pedidos_desconto_check CHECK (desconto >= 0)")
    op.execute("CREATE INDEX idx_pedidos_cupom ON pedidos (cupom_id) WHERE cupom_id IS NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE pedidos DROP COLUMN IF EXISTS desconto")
    op.execute("ALTER TABLE pedidos DROP COLUMN IF EXISTS cupom_id")
    op.execute("DROP TABLE IF EXISTS cupons")
    op.execute("ALTER TABLE tipos_ingresso DROP COLUMN IF EXISTS vendas_fim")
    op.execute("ALTER TABLE tipos_ingresso DROP COLUMN IF EXISTS vendas_inicio")
