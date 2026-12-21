"""Limite de ingressos por pessoa em cada evento e nome dos convidados.

- eventos.limite_por_pessoa: quantos ingressos cada conta pode ter no evento (1 a 10).
  Eventos que já existiam ficam com 10, que era a regra fixa até aqui.
- ingressos.nome_convidado: nome de quem vai usar o ingresso, quando não é quem comprou.

Revisão: 0010_limite_e_convidados
Anterior: 0009_controle_vendas
"""
from alembic import op

revision = "0010_limite_e_convidados"
down_revision = "0009_controle_vendas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE eventos ADD COLUMN limite_por_pessoa INT NOT NULL DEFAULT 10 "
        "CONSTRAINT eventos_limite_por_pessoa_check CHECK (limite_por_pessoa BETWEEN 1 AND 10)"
    )
    op.execute("ALTER TABLE ingressos ADD COLUMN nome_convidado VARCHAR(100)")


def downgrade() -> None:
    op.execute("ALTER TABLE ingressos DROP COLUMN IF EXISTS nome_convidado")
    op.execute("ALTER TABLE eventos DROP COLUMN IF EXISTS limite_por_pessoa")
