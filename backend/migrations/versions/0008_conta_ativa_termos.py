"""Contas: desativação pelo admin, aceite dos termos e exclusão pela própria pessoa.

- usuarios.ativo: falso = conta desativada pelo administrador (não entra no site)
- usuarios.termos_aceitos_em: quando a pessoa aceitou os termos e a política de
  privacidade no cadastro (contas antigas ficam nulas)
- usuarios.excluido_em: quando a pessoa excluiu a conta. Os dados pessoais são
  apagados (nome e e-mail trocados), mas os registros de venda continuam, sem eles.

Revisão: 0008_conta_ativa_termos
Anterior: 0007_categoria_evento
"""
from alembic import op

revision = "0008_conta_ativa_termos"
down_revision = "0007_categoria_evento"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE usuarios ADD COLUMN ativo BOOLEAN NOT NULL DEFAULT TRUE")
    op.execute("ALTER TABLE usuarios ADD COLUMN termos_aceitos_em TIMESTAMPTZ")
    op.execute("ALTER TABLE usuarios ADD COLUMN excluido_em TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS excluido_em")
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS termos_aceitos_em")
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS ativo")
